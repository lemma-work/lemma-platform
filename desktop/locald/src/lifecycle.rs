//! Closing admission before draining prevents startup and recovery racing cleanup.
use std::io;
use std::sync::{Condvar, Mutex, PoisonError};
use std::time::{Duration, Instant};

/// Why `enter_within` did not admit an operation.
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Refused {
    /// Lemma is stopping; nothing new starts.
    Stopping,
    /// Another operation held the lifecycle for the whole wait.
    StillBusy,
}

#[derive(Default)]
struct State {
    active: bool,
    closing: bool,
    /// Threads blocked in `wait_idle` right now. Test-only: see
    /// `wait_for_waiter`.
    #[cfg(test)]
    waiters: usize,
}

#[derive(Default)]
pub(crate) struct Lifecycle {
    state: Mutex<State>,
    idle: Condvar,
    /// Signalled whenever a thread blocks in `wait_idle`.
    #[cfg(test)]
    waiting: Condvar,
}

impl Lifecycle {
    pub fn begin(&self) -> Result<(), ()> {
        let mut state = self.state.lock().expect("lifecycle lock poisoned");
        if state.active || state.closing {
            return Err(());
        }
        state.active = true;
        Ok(())
    }

    pub fn finish(&self) {
        let mut state = self.state.lock().unwrap_or_else(PoisonError::into_inner);
        state.active = false;
        self.idle.notify_all();
    }

    /// Take the lifecycle for the life of the returned guard.
    ///
    /// `None` when another operation already owns it, exactly as `begin` fails.
    pub fn enter(&self) -> Option<Finish<'_>> {
        self.begin().ok().map(|()| Finish(self))
    }

    /// Take the lifecycle for the life of the returned guard, waiting up to
    /// `patience` for an operation that already holds it.
    ///
    /// For commands that arrive together and only need their turn. The page
    /// that connects this computer sends "who is signed in" and "pair" at
    /// once; refusing the second as busy dropped the pairing, and nothing
    /// asked again until the app was restarted. Stopping still refuses at
    /// once, and so does a lifecycle that closes during the wait.
    pub fn enter_within(&self, patience: Duration) -> Result<Finish<'_>, Refused> {
        let deadline = Instant::now() + patience;
        let mut state = self.state.lock().expect("lifecycle lock poisoned");
        loop {
            if state.closing {
                return Err(Refused::Stopping);
            }
            if !state.active {
                state.active = true;
                return Ok(Finish(self));
            }
            let left = deadline.saturating_duration_since(Instant::now());
            if left.is_zero() {
                return Err(Refused::StillBusy);
            }
            #[cfg(test)]
            {
                state.waiters += 1;
                self.waiting.notify_all();
            }
            state = self
                .idle
                .wait_timeout(state, left)
                .expect("lifecycle lock poisoned")
                .0;
            #[cfg(test)]
            {
                state.waiters -= 1;
            }
        }
    }

    /// Release a lifecycle that was begun elsewhere, when this guard drops.
    ///
    /// For the common shape where admission is decided on the request thread
    /// -- so a busy caller is told so immediately -- and the work runs on a
    /// spawned one. Taken as the first line of that thread, so the release
    /// happens however the thread ends.
    pub fn finish_on_drop(&self) -> Finish<'_> {
        Finish(self)
    }

    /// Whether an operation holds the lifecycle right now -- the thing a
    /// shutdown's `wait_idle` would wait for. Unlike `busy`, a closing
    /// lifecycle with nothing in flight is not in use.
    pub fn in_use(&self) -> bool {
        self.state.lock().expect("lifecycle lock poisoned").active
    }

    pub fn busy(&self) -> bool {
        let state = self.state.lock().expect("lifecycle lock poisoned");
        state.active || state.closing
    }

    pub fn request_shutdown(&self) -> bool {
        let mut state = self.state.lock().expect("lifecycle lock poisoned");
        if state.closing {
            return false;
        }
        state.closing = true;
        // Wakes anything queued in `enter_within`, which then sees `closing`
        // and gives up instead of waiting out its patience. `wait_idle`
        // re-checks `active` and goes back to sleep.
        self.idle.notify_all();
        true
    }

    pub fn checkpoint(&self) -> io::Result<()> {
        if self.state.lock().expect("lifecycle lock poisoned").closing {
            Err(io::Error::new(
                io::ErrorKind::Interrupted,
                "local operation cancelled because Lemma is stopping",
            ))
        } else {
            Ok(())
        }
    }

    pub fn wait_idle(&self) {
        let mut state = self.state.lock().expect("lifecycle lock poisoned");
        while state.active {
            #[cfg(test)]
            {
                state.waiters += 1;
                self.waiting.notify_all();
            }
            state = self.idle.wait(state).expect("lifecycle lock poisoned");
            #[cfg(test)]
            {
                state.waiters -= 1;
            }
        }
    }

    /// Wait up to `timeout` for a thread to block in `wait_idle`.
    ///
    /// For a test that holds an operation open to show that something waits
    /// for it. Having spawned the waiter is not enough: on a loaded machine its
    /// thread can first run after the operation has finished, find nothing to
    /// wait for, and pass straight through. When this returns true the waiter
    /// has released the lock inside `wait_idle`, so it stays blocked until the
    /// operation finishes.
    #[cfg(test)]
    pub fn wait_for_waiter(&self, timeout: std::time::Duration) -> bool {
        let state = self.state.lock().expect("lifecycle lock poisoned");
        let (_state, waited) = self
            .waiting
            .wait_timeout_while(state, timeout, |state| state.waiters == 0)
            .expect("lifecycle lock poisoned");
        !waited.timed_out()
    }
}

/// Run something that touches running services, but only while holding the
/// lifecycle. Returns `None` when another operation already owns it.
///
/// The caller decides what to do instead; there is no waiting here, because
/// every caller so far is on an exit path where waiting is the wrong answer.
pub(crate) fn guarded<T>(lifecycle: &Lifecycle, work: impl FnOnce() -> T) -> Option<T> {
    let _finish = lifecycle.enter()?;
    Some(work())
}

/// Releases the lifecycle when dropped, including while unwinding.
///
/// A `finish()` paired by hand is skipped by a panic or an early return, which
/// leaves `active` set for the rest of the process: every later operation is
/// refused as "already working", and `wait_idle` on the quit path never
/// returns. Holding this instead releases it on every exit.
#[must_use = "the lifecycle is released when this guard is dropped"]
pub(crate) struct Finish<'a>(&'a Lifecycle);

impl Drop for Finish<'_> {
    fn drop(&mut self) {
        self.0.finish();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{mpsc, Arc};
    use std::time::Duration;

    #[test]
    fn shutdown_during_work_closes_admission_and_drains_before_cleanup() {
        let lifecycle = Arc::new(Lifecycle::default());
        lifecycle.begin().unwrap();
        assert!(lifecycle.request_shutdown());
        assert!(!lifecycle.request_shutdown());
        assert!(lifecycle.begin().is_err());
        assert_eq!(
            lifecycle.checkpoint().unwrap_err().kind(),
            io::ErrorKind::Interrupted
        );
        let (cleaned, result) = mpsc::channel();
        let worker_lifecycle = Arc::clone(&lifecycle);
        let worker = std::thread::spawn(move || {
            worker_lifecycle.wait_idle();
            cleaned.send(()).unwrap();
        });
        assert!(result.recv_timeout(Duration::from_millis(30)).is_err());
        lifecycle.finish();
        result.recv_timeout(Duration::from_secs(1)).unwrap();
        worker.join().unwrap();
        assert!(
            lifecycle.begin().is_err(),
            "completion must not reopen admission"
        );
    }

    /// Quitting while a start is in flight must not kill that start.
    ///
    /// Closing a public exposure restarts the backend and frontend to put
    /// their origins back, and `stop_all` runs whether or not a startup is in
    /// progress -- so the quit path did exactly that to the processes a start
    /// was still health-gating, and reported "process exited" to the user who
    /// had asked to quit. The caller now gets `None` and closes the tunnel on
    /// its own instead, which is the half that must not outlive the app.
    #[test]
    fn work_that_restarts_services_stands_aside_for_an_operation_in_flight() {
        let lifecycle = Lifecycle::default();

        let ran = std::cell::Cell::new(false);
        assert_eq!(guarded(&lifecycle, || ran.set(true)), Some(()));
        assert!(ran.get(), "an idle lifecycle admits the work");
        assert!(
            !lifecycle.busy(),
            "the guard must be released however the work ended"
        );

        lifecycle.begin().expect("a start takes the lifecycle");
        let ran_during = std::cell::Cell::new(false);
        assert_eq!(guarded(&lifecycle, || ran_during.set(true)), None);
        assert!(
            !ran_during.get(),
            "a restart must not run underneath a start that is still gating"
        );

        lifecycle.finish();
        assert_eq!(guarded(&lifecycle, || 7), Some(7), "and it recovers after");
    }

    /// The case the old test's own comment claimed and never exercised.
    ///
    /// "The guard must be released however the work ended" -- and then it only
    /// ever ended the work normally. A panic inside `guarded` left the
    /// lifecycle taken for the life of the process.
    #[test]
    fn work_that_panics_still_releases_the_lifecycle() {
        let lifecycle = Lifecycle::default();

        let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            guarded(&lifecycle, || panic!("the work failed"))
        }));

        assert!(outcome.is_err(), "the panic still reaches the caller");
        assert!(!lifecycle.busy(), "and the lifecycle is free again");
        assert!(
            lifecycle.enter().is_some(),
            "so the next operation is admitted"
        );
    }

    /// A thread that was admitted elsewhere releases on the way out, whatever
    /// the way out is.
    #[test]
    fn a_thread_that_panics_after_admission_releases_the_lifecycle() {
        let lifecycle = Arc::new(Lifecycle::default());
        lifecycle.begin().expect("admitted on the request thread");

        let worker = Arc::clone(&lifecycle);
        let joined = std::thread::spawn(move || {
            let _finish = worker.finish_on_drop();
            panic!("host operation requires manager");
        })
        .join();

        assert!(joined.is_err());
        assert!(
            !lifecycle.busy(),
            "a panicking operation wedged every later one"
        );
        lifecycle.wait_idle();
    }

    /// The pairing that never happened: "who is signed in" held the Agent
    /// Host's lifecycle for a quarter of a second, and the pair that arrived
    /// during it was refused as busy. It now waits for its turn.
    #[test]
    fn a_command_that_arrives_mid_operation_waits_its_turn() {
        let lifecycle = Arc::new(Lifecycle::default());
        lifecycle
            .begin()
            .expect("the first command takes the lifecycle");

        let (admitted, outcome) = mpsc::channel();
        let queued = Arc::clone(&lifecycle);
        let worker = std::thread::spawn(move || {
            let finish = queued.enter_within(Duration::from_secs(30));
            admitted.send(finish.is_ok()).unwrap();
            assert!(queued.in_use(), "admitted means holding it");
        });

        assert!(
            lifecycle.wait_for_waiter(Duration::from_secs(5)),
            "the second command must wait, not be turned away"
        );
        assert!(outcome.recv_timeout(Duration::from_millis(30)).is_err());
        lifecycle.finish();
        assert_eq!(outcome.recv_timeout(Duration::from_secs(5)), Ok(true));
        worker.join().unwrap();
        assert!(!lifecycle.busy(), "and it releases its turn when done");
    }

    #[test]
    fn a_waiting_command_gives_up_after_its_patience() {
        let lifecycle = Lifecycle::default();
        lifecycle.begin().unwrap();
        assert_eq!(
            lifecycle.enter_within(Duration::from_millis(20)).err(),
            Some(Refused::StillBusy)
        );
        assert!(
            lifecycle.in_use(),
            "giving up must not release someone else's operation"
        );
        lifecycle.finish();
        assert!(lifecycle.enter_within(Duration::ZERO).is_ok());
    }

    /// Quitting must not wait out a queued command's patience, and must not
    /// let it start after cleanup has begun.
    #[test]
    fn stopping_turns_away_a_waiting_command_at_once() {
        let lifecycle = Arc::new(Lifecycle::default());
        lifecycle.begin().unwrap();

        let (refused, outcome) = mpsc::channel();
        let queued = Arc::clone(&lifecycle);
        let worker = std::thread::spawn(move || {
            refused
                .send(queued.enter_within(Duration::from_secs(60)).err())
                .unwrap();
        });
        assert!(lifecycle.wait_for_waiter(Duration::from_secs(5)));
        assert!(lifecycle.request_shutdown());
        assert_eq!(
            outcome.recv_timeout(Duration::from_secs(5)),
            Ok(Some(Refused::Stopping)),
            "while the operation in flight still holds the lifecycle"
        );
        worker.join().unwrap();
        lifecycle.finish();
        assert_eq!(
            lifecycle.enter_within(Duration::ZERO).err(),
            Some(Refused::Stopping)
        );
    }

    #[test]
    fn completion_before_shutdown_does_not_lose_a_wakeup() {
        let lifecycle = Lifecycle::default();
        lifecycle.begin().unwrap();
        lifecycle.finish();
        lifecycle.begin().unwrap();
        lifecycle.finish();
        assert!(lifecycle.request_shutdown());
        lifecycle.wait_idle();
        assert!(lifecycle.busy());
    }
}
