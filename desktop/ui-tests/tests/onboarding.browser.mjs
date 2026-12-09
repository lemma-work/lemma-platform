import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { chromium } from 'playwright';
import { launchSplash } from '../drivers/splash.mjs';

let browser;
before(async () => {
  browser = await chromium.launch({ channel: process.env.LEMMA_TEST_BROWSER_CHANNEL || undefined });
});
after(async () => { await browser?.close(); });

// The fixture moved to drivers/splash.mjs when the startup suite needed the
// same one. This keeps the local name, so nothing below had to change.
async function onboarding(t, options = {}) {
  return launchSplash(browser, t, options);
}

async function deploymentCalls(page) {
  return page.evaluate(() => window.__fixture.calls.filter(call =>
    ['set_connection_mode', 'start', 'reset_local_data', 'reset_full_reinstall'].includes(call.command)));
}

test('shutdown shows its purpose before the daemon supplies a snapshot', async t => {
  for (const intent of ['quit', 'stop']) {
    const page = await onboarding(t, { intent, initialState: {}, deferState: true });
    assert.equal(await page.locator('#line').textContent(),
      intent === 'quit' ? 'Stopping Lemma.' : 'Winding down.');
    assert.deepEqual(await deploymentCalls(page), []);
  }
});

test('shutdown ignores stale startup readiness and retries shutdown without starting services', async t => {
  const page = await onboarding(t, { intent: 'quit', initialState: {
    mode: 'local', phaseKey: 'supertokens', status: 'Starting authentication', running: true,
  } });
  await page.getByText('Stopping Lemma.', { exact: true }).waitFor();
  await page.evaluate(() => window.__fixture.renderState({
    mode: 'local', phaseKey: 'ready', ready: true, running: true,
  }));
  assert.equal(await page.locator('#open-app').count(), 1);
  assert.equal(await page.locator('#open-app').isVisible(), false);
  await page.evaluate(() => window.__fixture.renderState({
    mode: 'local', phaseKey: 'stopping', error: true, status: 'The runtime did not stop',
  }));
  await page.getByRole('button', { name: 'Retry shutdown', exact: true }).click();
  const calls = await page.evaluate(() => window.__fixture.calls.filter(call =>
    ['stop', 'start', 'open_app', 'set_connection_mode'].includes(call.command)));
  assert.deepEqual(calls, [{ command: 'stop', args: { includeInfra: true } }]);
});

// The quit case above was guarded; Stop was not. Stop puts the same splash up
// after the daemon admits the operation, and a snapshot taken just before that
// still says ready -- which used to reach `scheduleReadyOpen` and navigate the
// window into a workspace whose services were going away, 650ms later.
test('stopping ignores stale readiness instead of opening the workspace it is shutting down', async t => {
  const page = await onboarding(t, { intent: 'stop', initialState: {
    mode: 'local', phaseKey: 'stopping', status: 'Stopping services', running: true,
  } });
  await page.getByText('Winding down.', { exact: true }).waitFor();

  await page.evaluate(() => window.__fixture.renderState({
    mode: 'local', phaseKey: 'ready', ready: true, running: true,
  }));
  // Longer than the 650ms the ready screen waits before opening on its own.
  await page.waitForTimeout(900);

  assert.equal(await page.locator('#open-app').isVisible(), false,
    'a stop must not offer to open the workspace');
  assert.deepEqual(
    await page.evaluate(() => window.__fixture.calls.filter(call =>
      ['open_app', 'start'].includes(call.command))),
    [],
    'a stale ready snapshot must not start or open anything',
  );
  assert.equal(await page.getByText('Winding down.', { exact: true }).count(), 1,
    'the screen must keep saying what is actually happening');
});

// Keyboard and screen-reader users, on the two screens everybody sees first.
test('choosing local keeps focus on screen and announces a failure', async t => {
  const page = await onboarding(t, { initialState: { mode: 'undecided' } });

  await page.getByRole('button', { name: /Set up on this Mac/ }).click();
  // Clicking hid the button that had focus. Without a move, focus falls to
  // <body>: nothing is announced and Tab restarts from the top of the page.
  assert.equal(
    await page.evaluate(() => document.activeElement?.id),
    'confirm-local',
    'focus must follow the user to the screen they just opened',
  );

  // A failure has to be spoken, not merely drawn.
  assert.equal(
    await page.locator('#local-setup-error').getAttribute('role'),
    'alert',
  );
  assert.equal(await page.locator('#errwrap').getAttribute('role'), 'alert');
});

test('every control on the splash shows keyboard focus', async t => {
  const page = await onboarding(t, { initialState: { mode: 'undecided' } });
  // `all: unset` on the corner controls removed the user-agent ring too, so
  // these were the only things on screen a keyboard user could not locate.
  for (const id of ['toggle-log', 'open-recovery', 'switch-mode']) {
    // Reached with the keyboard, because that is what `:focus-visible` is for;
    // then read from the element itself, since a pseudo-class cannot be asked
    // for through getComputedStyle's pseudo-element argument.
    const ring = await page.evaluate((target) => {
      const button = document.getElementById(target);
      if (!button) return 'missing';
      button.hidden = false;
      button.focus({ focusVisible: true });
      const style = getComputedStyle(button);
      return style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0
        ? 'ring'
        : `none (${style.outlineStyle} ${style.outlineWidth})`;
    }, id);
    assert.equal(ring, 'ring', `${id} must show where the keyboard is`);
  }
});

test('opening or reloading the splash never duplicates shell-owned startup', async t => {
  for (const windows of [false, true]) {
    for (const phaseKey of ['boot', 'stopped']) {
      const page = await onboarding(t, { windows, initialState: {
        mode: 'local', phaseKey, running: false, ready: false, error: false,
      } });
      assert.deepEqual(await deploymentCalls(page), [], `${phaseKey} page load must only observe`);
      await page.reload();
      assert.equal(await page.locator('#orb canvas').count(), 0, 'reduced motion must not create a continuously rendered WebGL surface');
      assert.deepEqual(await deploymentCalls(page), [], `${phaseKey} reload must only observe`);
      if (phaseKey === 'stopped') {
        await page.getByRole('button', { name: 'Start Lemma', exact: true }).click();
        assert.deepEqual((await deploymentCalls(page)).map(call => call.command), ['start']);
      }
    }
  }
});

test('deployment choices disclose storage and execution before cloud sign-in', async t => {
  const page = await onboarding(t);
  const chooser = page.locator('#choose');
  assert.match(await chooser.innerText(), /Workspace data.*Lemma Cloud/);
  assert.match(await chooser.innerText(), /coding agents.*this computer/);
  assert.match(await chooser.innerText(), /stored application data.*this Mac/);
  assert.match(await chooser.innerText(), /providers.*connectors.*internet/);
  assert.deepEqual(await deploymentCalls(page), []);
  await page.getByRole('button', { name: 'Sign up for Lemma Cloud', exact: true }).click();
  assert.deepEqual(await deploymentCalls(page), [{ command: 'set_connection_mode', args: { mode: 'hosted' } }]);
});

test('connecting to your own server checks it in the shell and says why it was refused', async t => {
  const page = await onboarding(t);
  const form = page.locator('#server-form');
  assert.equal(await form.isVisible(), false);
  await page.getByRole('button', { name: 'Connect to your own Lemma server', exact: true }).click();
  assert.equal(await form.isVisible(), true);
  assert.equal(await page.locator('#server-url').evaluate(el => el === document.activeElement), true);

  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  assert.match(await page.locator('#server-setup-error').innerText(), /Enter your Lemma server's address/);
  assert.deepEqual(await deploymentCalls(page), [], 'an empty address must not reach the shell');

  await page.evaluate(() => { window.__fixture.rejectServer = true; });
  await page.locator('#server-url').fill('typo.example');
  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  await page.getByText("doesn't look like a Lemma server", { exact: false }).waitFor();
  assert.equal(await page.locator('#choose').isVisible(), true, 'a refused server leaves the chooser up');
  assert.equal(await page.locator('.server-hint').isVisible(), false, 'the error takes the hint\'s place');

  await page.evaluate(() => { window.__fixture.rejectServer = false; window.__fixture.calls = []; });
  await page.locator('#server-url').fill('acme.example');
  await page.getByRole('button', { name: 'Connect', exact: true }).click();
  assert.deepEqual(await deploymentCalls(page), [
    { command: 'set_connection_mode', args: { mode: 'hosted', server: 'acme.example' } },
  ]);
});

for (const colorScheme of ['light', 'dark']) {
  for (const viewport of [{ width: 980, height: 680 }, { width: 1280, height: 860 }]) {
    test(`welcome fits ${viewport.width}×${viewport.height} in ${colorScheme} mode without scrolling`, async t => {
      const page = await onboarding(t, { viewport, colorScheme });
      await page.getByRole('heading', { name: 'Where should Lemma run?' }).waitFor();
      for (const name of ['Sign up for Lemma Cloud', 'Set up on this Mac']) {
        const button = page.getByRole('button', { name, exact: true });
        const bounds = await button.boundingBox();
        assert.ok(bounds && bounds.x >= 0 && bounds.y >= 0);
        assert.ok(bounds.x + bounds.width <= viewport.width);
        assert.ok(bounds.y + bounds.height <= viewport.height, `${name} must be visible without scrolling`);
        assert.equal(await button.isEnabled(), true);
      }
      assert.equal(await page.locator('#scene').evaluate(el => el.scrollHeight <= el.clientHeight), true);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      assert.equal(await page.locator('#orb').isVisible(), false);
      assert.equal(await page.locator('#whisper').isVisible(), false);
      if (process.env.LEMMA_UI_SCREENSHOT_DIR) {
        await page.screenshot({ path: `${process.env.LEMMA_UI_SCREENSHOT_DIR}/welcome-${viewport.width}-${colorScheme}.png` });
      }
    });
  }
}

test('Cloud is the recommended, initial keyboard action, and both choices say what they cost', async t => {
  const page = await onboarding(t);
  assert.equal(await page.getByRole('button', { name: 'Sign up for Lemma Cloud', exact: true }).evaluate(el => el === document.activeElement), true);
  const copy = await page.locator('#choose').innerText();
  assert.match(copy, /Lemma Cloud\s*Recommended/);
  assert.match(copy, /Free · no account/);
  assert.match(copy, /Agents and schedules pause while it sleeps/);
  assert.match(copy, /Agents and schedules run even while this Mac is off/);
  assert.match(copy, /Local agents need this computer running/);
  assert.deepEqual(await deploymentCalls(page), []);
  await page.keyboard.press('Enter');
  assert.deepEqual(await deploymentCalls(page), [{ command: 'set_connection_mode', args: { mode: 'hosted' } }]);
});

test('local review and Back do not install; explicit confirmation installs once', async t => {
  const page = await onboarding(t);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  const review = page.locator('#local-confirm');
  assert.match(await review.innerText(), /service images/);
  assert.match(await review.innerText(), /Download and storage needs depend on the release and cached files/);
  assert.match(await review.innerText(), /Interrupted runtime downloads can resume/);
  assert.match(await review.innerText(), /send data to their providers/);
  assert.match(await review.innerText(), /macOS may ask for Local Network access/);
  assert.deepEqual(await deploymentCalls(page), []);
  await page.getByRole('button', { name: 'Back', exact: true }).click();
  assert.deepEqual(await deploymentCalls(page), []);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  assert.deepEqual(await deploymentCalls(page), [{ command: 'set_connection_mode', args: { mode: 'local' } }]);
});

// The Cloud failure was a lowercase footnote in the status line -- which the
// welcome screen hides -- so pressing the button appeared to do nothing.
test('a Cloud handoff that fails says so as an alert beside the button', async t => {
  const page = await onboarding(t);
  await page.evaluate(() => { window.__fixture.rejectInstall = true; });
  await page.getByRole('button', { name: 'Sign up for Lemma Cloud', exact: true }).click();
  const alert = page.locator('#cloud-setup-error');
  await alert.waitFor({ state: 'visible' });
  assert.equal(await alert.getAttribute('role'), 'alert');
  assert.match(await alert.textContent(), /^Couldn't open Lemma Cloud\. Check your connection and try again\./);
  await page.evaluate(() => { window.__fixture.rejectInstall = false; });
  await page.getByRole('button', { name: 'Sign up for Lemma Cloud', exact: true }).click();
  await alert.waitFor({ state: 'hidden' });
});

test('the local review says there is no account, and that the AI is chosen during setup', async t => {
  const page = await onboarding(t);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  const review = await page.locator('#local-confirm').innerText();
  assert.match(review, /There's no account to make\./);
  assert.match(review, /You'll choose which AI does the work as you set up: Claude Code, Codex, a model server like Ollama, or your own key\./);
});

test('while it downloads, the name and what you do are asked and kept', async t => {
  const page = await onboarding(t);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  await name.fill('Ada');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.getByRole('button', { name: 'Sales', exact: true }).click();
  await page.getByRole('button', { name: 'Founder', exact: true }).click();
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await page.getByText('Thanks, Ada. Your Lemma will be ready when this finishes.').waitFor();
  const kept = await page.evaluate(() => window.__fixture.calls.filter(call => call.command === 'remember_first_run').map(call => call.args.answers));
  // Each answer is kept as it is given, so the download finishing loses none.
  assert.deepEqual(kept, [
    { first_name: 'Ada', jobs: [] },
    { first_name: 'Ada', jobs: ['SALES', 'FOUNDER'] },
  ]);
  assert.deepEqual(await deploymentCalls(page), [{ command: 'set_connection_mode', args: { mode: 'local' } }]);
});

async function holds(page) {
  return page.evaluate(() => window.__fixture.calls
    .filter(call => call.command === 'hold_first_run_open').map(call => call.args.holding));
}

const DOWNLOADING = { mode: 'local', phaseKey: 'download', status: 'downloading', progress: 20, running: true, ready: false, error: false, setup: true };

// The shell opens a ready workspace on its own, and that used to take the
// window from somebody mid-answer: what they were typing went, and a save
// could land after the workspace had already read the answers. The page
// therefore asks the shell to hold while a question is up, and lets go only
// once the last answer has landed.
test('the shell is asked not to open the workspace while a question is on screen', async t => {
  const page = await onboarding(t, { initialState: DOWNLOADING });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'name', first_name: '' })));
  await page.reload();
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  assert.deepEqual(await holds(page), [true], 'a question on screen holds the open');
  await name.fill('Ada');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  assert.deepEqual(await holds(page), [true, true], 'each question renews the hold');
  await page.evaluate(() => { window.__fixture.holdSaves = true; });
  await page.getByRole('button', { name: 'Sales', exact: true }).click();
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await page.waitForFunction(() => window.__fixture.releaseSaves.length === 1);
  await page.waitForTimeout(300);
  assert.deepEqual(await holds(page), [true, true], 'still held while the last answer lands');
  await page.evaluate(() => window.__fixture.releaseSaves.forEach(release => release()));
  await page.waitForFunction(() => window.__fixture.calls.some(call =>
    call.command === 'hold_first_run_open' && call.args.holding === false));
  assert.deepEqual(await holds(page), [true, true, false]);
});

test('going back to the choice ends the questions, their hold and what was kept of them', async t => {
  const page = await onboarding(t);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.evaluate(() => { window.__fixture.rejectInstall = true; });
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  await page.getByText('Not enough disk space for the local runtime.', { exact: false }).waitFor();
  assert.equal(await page.locator('#while-you-wait').isVisible(), false);
  assert.equal(await page.evaluate(() => localStorage.getItem('lemma.first-run.asking')), null);
  assert.deepEqual(await holds(page), [true, false]);
  await page.getByRole('button', { name: 'Back', exact: true }).click();
  await page.locator('#choose').waitFor({ state: 'visible' });
  assert.equal(await page.evaluate(() => localStorage.getItem('lemma.first-run.asking')), null);
});

test('the chooser clears questions kept for a setup that is not happening', async t => {
  const page = await onboarding(t);
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'work', first_name: 'Ada' })));
  await page.reload();
  await page.locator('#choose').waitFor({ state: 'visible' });
  assert.equal(await page.evaluate(() => localStorage.getItem('lemma.first-run.asking')), null);
  assert.equal(await page.locator('#while-you-wait').isVisible(), false);
});

test('questions left behind by a page that went to the workspace do not come back later', async t => {
  const page = await onboarding(t, { initialState: DOWNLOADING });
  // Left a minute ago: the page went to the workspace, and this is a later start.
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking',
    JSON.stringify({ stage: 'work', first_name: 'Ada', left_at: Date.now() - 60_000 })));
  await page.reload();
  await page.waitForTimeout(300);
  assert.equal(await page.locator('#while-you-wait').isVisible(), false);
  assert.equal(await page.evaluate(() => localStorage.getItem('lemma.first-run.asking')), null);
  assert.deepEqual(await holds(page), []);
});

test('leaving the page lets go of the hold and marks the questions as left', async t => {
  const page = await onboarding(t, { initialState: DOWNLOADING });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'work', first_name: 'Ada' })));
  await page.reload();
  await page.getByText("What do you do? I'll pick the apps that fit.").waitFor();
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent('pagehide')));
  assert.deepEqual(await holds(page), [true, false]);
  const kept = await page.evaluate(() => JSON.parse(localStorage.getItem('lemma.first-run.asking')));
  assert.equal(kept.stage, 'work');
  assert.equal(typeof kept.left_at, 'number');
  // A reload is the rebuilt window coming straight back: it carries on.
  await page.reload();
  await page.getByText("What do you do? I'll pick the apps that fit.").waitFor();
  assert.equal(
    (await page.evaluate(() => JSON.parse(localStorage.getItem('lemma.first-run.asking')))).left_at,
    undefined,
    'picked up again, it is no longer left',
  );
});

test('the questions are named for the one showing, and finishing them keeps the keyboard in place', async t => {
  const page = await onboarding(t, { initialState: DOWNLOADING });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'name', first_name: '' })));
  await page.reload();
  const region = page.locator('#while-you-wait');
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  assert.equal(await region.getAttribute('aria-labelledby'), 'wait-name-label');
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'wait-first-name');
  await name.fill('Ada');
  await name.press('Enter');
  assert.equal(await region.getAttribute('aria-labelledby'), 'wait-work-label');
  assert.equal(await page.evaluate(() => document.activeElement?.dataset.job), 'SALES');
  await page.getByRole('button', { name: 'Skip', exact: true }).click();
  assert.equal(await region.getAttribute('aria-labelledby'), 'wait-kicker');
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'while-you-wait',
    'the button pressed has gone; focus must not fall to the page');
  // Showing, and still empty, before its words arrive: a live region that
  // appears already holding them is not announced.
  const thanks = page.locator('#wait-thanks');
  assert.equal(await thanks.getAttribute('role'), 'status');
  assert.equal(await thanks.evaluate(line => line.hidden), false);
  assert.equal(await thanks.textContent(), '');
  await page.getByText('Thanks, Ada. Your Lemma will be ready when this finishes.').waitFor();
});

test('choosing local does not focus a field the rebuilt window is about to replace', async t => {
  const page = await onboarding(t);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  await page.getByRole('textbox', { name: 'What should I call you?' }).waitFor();
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'while-you-wait');
});

test('the questions come back where they stopped after the window is rebuilt for local mode', async t => {
  // Choosing local rebuilds the app's window, so the page loads again into a
  // local start a moment after "Install local services".
  const starting = { mode: 'local', phaseKey: 'download', status: 'downloading', progress: 20, running: true, ready: false, error: false, setup: true };
  const page = await onboarding(t, { initialState: starting });
  // An ordinary start -- an install that was set up long ago -- asks nothing.
  assert.equal(await page.locator('#while-you-wait').isVisible(), false);
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'work', first_name: 'Ada' })));
  await page.reload();
  await page.getByText("What do you do? I'll pick the apps that fit.").waitFor();
  assert.equal(await page.getByRole('textbox', { name: 'What should I call you?' }).isVisible(), false);
  await page.getByRole('button', { name: 'Engineering', exact: true }).click();
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await page.getByText('Thanks, Ada. Your Lemma will be ready when this finishes.').waitFor();
});

test('an unanswered question outlasts a server that is already up, and the open waits for its answer', async t => {
  // The reload can land after the server finished: the questions were still
  // asked, and opening the workspace took them away mid-answer.
  const ready = { mode: 'local', phaseKey: 'ready', status: 'ready', progress: 100, running: true, ready: true, error: false, setup: true };
  const page = await onboarding(t, { initialState: ready });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'work', first_name: 'Ada' })));
  await page.reload();
  await page.getByText("What do you do? I'll pick the apps that fit.").waitFor();
  await page.waitForTimeout(1000);
  const opened = () => page.evaluate(() => window.__fixture.calls.filter(call => call.command === 'open_app').length);
  assert.equal(await opened(), 0, 'the workspace waits for the answer');
  // The save starts and is held: the workspace reads the answers as it
  // loads, so it must not open until the save has landed, not merely begun.
  await page.evaluate(() => { window.__fixture.holdSaves = true; });
  await page.getByRole('button', { name: 'Sales', exact: true }).click();
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await page.waitForFunction(() => window.__fixture.releaseSaves.length === 1);
  await page.waitForTimeout(1000);
  assert.equal(await opened(), 0, 'not opened while the save is still landing');
  await page.evaluate(() => window.__fixture.releaseSaves.forEach(release => release()));
  await page.waitForFunction(() => window.__fixture.calls.some(call => call.command === 'open_app'));
  assert.equal(await opened(), 1);
});

test('opening Lemma by hand also waits for the last answer to be saved', async t => {
  const ready = { mode: 'local', phaseKey: 'ready', status: 'ready', progress: 100, running: true, ready: true, error: false, setup: true };
  const page = await onboarding(t, { initialState: ready });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'name', first_name: '' })));
  await page.reload();
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  await page.evaluate(() => { window.__fixture.holdSaves = true; });
  await name.fill('Ada');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.waitForFunction(() => window.__fixture.releaseSaves.length === 1);
  // The person presses Open Lemma while that save is still landing.
  await page.getByRole('button', { name: 'Open Lemma', exact: true }).click();
  await page.waitForTimeout(1000);
  const opened = () => page.evaluate(() => window.__fixture.calls.filter(call => call.command === 'open_app').length);
  assert.equal(await opened(), 0, 'not opened while the save is still landing');
  await page.evaluate(() => window.__fixture.releaseSaves.forEach(release => release()));
  await page.waitForFunction(() => window.__fixture.calls.some(call => call.command === 'open_app'));
  assert.equal(await page.evaluate(() => localStorage.getItem('lemma.first-run.asking')), null, 'opening ends the questions');
});

test('once opening starts no answer is taken, so none can land after the workspace reads them', async t => {
  const ready = { mode: 'local', phaseKey: 'ready', status: 'ready', progress: 100, running: true, ready: true, error: false, setup: true };
  const page = await onboarding(t, { initialState: ready });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'name', first_name: '' })));
  await page.reload();
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  await page.evaluate(() => { window.__fixture.holdSaves = true; });
  await name.fill('Ada');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.waitForFunction(() => window.__fixture.releaseSaves.length === 1);
  await page.getByRole('button', { name: 'Open Lemma', exact: true }).click();
  // The questions stop taking answers while the last save lands.
  assert.equal(await page.evaluate(() => document.getElementById('while-you-wait').inert), true);
  await page.evaluate(() => window.__fixture.releaseSaves.forEach(release => release()));
  await page.waitForFunction(() => window.__fixture.calls.some(call => call.command === 'open_app'));
  const saves = await page.evaluate(() => window.__fixture.calls.filter(call => call.command === 'remember_first_run').length);
  assert.equal(saves, 1, 'nothing was saved after opening began');
});

test('a window that will not open gives the questions back, still answerable', async t => {
  const ready = { mode: 'local', phaseKey: 'ready', status: 'ready', progress: 100, running: true, ready: true, error: false, setup: true };
  const page = await onboarding(t, { initialState: ready });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'name', first_name: '' })));
  await page.reload();
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  await name.fill('Ada');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.evaluate(() => { window.__fixture.rejectOpen = true; });
  await page.getByRole('button', { name: 'Open Lemma', exact: true }).click();
  await page.getByRole('button', { name: 'Try opening Lemma again', exact: true }).waitFor();
  assert.equal(await page.evaluate(() => document.getElementById('while-you-wait').inert), false);
  // Kept where it was, for a reload, and still taking answers.
  assert.deepEqual(await page.evaluate(() => JSON.parse(localStorage.getItem('lemma.first-run.asking'))), { stage: 'work', first_name: 'Ada' });
  await page.getByRole('button', { name: 'Sales', exact: true }).click();
  await page.getByRole('button', { name: 'Done', exact: true }).click();
  await page.waitForFunction(() => window.__fixture.calls.filter(call => call.command === 'remember_first_run').length === 2);
});

test('a server that fails while the last answer saves is not opened by hand', async t => {
  const ready = { mode: 'local', phaseKey: 'ready', status: 'ready', progress: 100, running: true, ready: true, error: false, setup: true };
  const page = await onboarding(t, { initialState: ready });
  await page.evaluate(() => localStorage.setItem('lemma.first-run.asking', JSON.stringify({ stage: 'name', first_name: '' })));
  await page.reload();
  const name = page.getByRole('textbox', { name: 'What should I call you?' });
  await name.waitFor();
  await page.evaluate(() => { window.__fixture.holdSaves = true; });
  await name.fill('Ada');
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.waitForFunction(() => window.__fixture.releaseSaves.length === 1);
  await page.getByRole('button', { name: 'Open Lemma', exact: true }).click();
  // The server goes while the save is still landing.
  await page.evaluate(() => window.__fixture.renderState({
    mode: 'local', phaseKey: 'error', error: true, running: false, ready: false, status: 'The local services stopped.',
  }));
  await page.evaluate(() => window.__fixture.releaseSaves.forEach(release => release()));
  await page.waitForTimeout(1000);
  const opened = await page.evaluate(() => window.__fixture.calls.filter(call => call.command === 'open_app').length);
  assert.equal(opened, 0, 'a workspace on a server that is not up is not opened');
  assert.equal(await page.evaluate(() => document.getElementById('while-you-wait').inert), false, 'the questions are given back');
  await page.getByRole('button', { name: 'Try again', exact: true }).waitFor();
});

test('skipping the questions keeps nothing and still says it is coming', async t => {
  const page = await onboarding(t);
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  await page.getByRole('button', { name: 'Next', exact: true }).click();
  await page.getByRole('button', { name: 'Skip', exact: true }).click();
  await page.getByText('Your Lemma will be ready when this finishes.').waitFor();
  const kept = await page.evaluate(() => window.__fixture.calls.filter(call => call.command === 'remember_first_run'));
  assert.deepEqual(kept, []);
});

test('a failed local setup keeps an actionable error and permits a deliberate retry', async t => {
  const page = await onboarding(t);
  await page.evaluate(() => { window.__fixture.rejectInstall = true; });
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  await page.getByText('Not enough disk space for the local runtime.', { exact: false }).waitFor();
  await page.evaluate(() => { window.__fixture.rejectInstall = false; });
  await page.getByRole('button', { name: 'Try local setup again', exact: true }).click();
  assert.equal((await deploymentCalls(page)).length, 2);
});

test('small Windows setup keeps both choices and installation controls reachable', async t => {
  const page = await onboarding(t, { viewport: { width: 640, height: 520 }, windows: true });
  const chooser = page.locator('#choose');
  assert.match(await chooser.innerText(), /this PC/);
  assert.doesNotMatch(await chooser.innerText(), /this Mac/);
  await page.getByRole('button', { name: 'Set up on this PC', exact: true }).click();
  assert.equal(await page.locator('#local-network-permission').isVisible(), false);
  await page.getByRole('button', { name: 'Install local services', exact: true }).scrollIntoViewIfNeeded();
  const bounds = await page.getByRole('button', { name: 'Install local services', exact: true }).boundingBox();
  assert.ok(bounds.x >= 0 && bounds.x + bounds.width <= 640, 'installation action fits the window width');
  assert.ok(bounds.y >= 0 && bounds.y + bounds.height <= 520, 'installation action can be scrolled into view');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  assert.deepEqual(await deploymentCalls(page), [{ command: 'set_connection_mode', args: { mode: 'local' } }]);
});

test('a connection failure keeps recovery readable and retries without offering data erasure', async t => {
  const page = await onboarding(t, { viewport: { width: 640, height: 520 } });
  await page.getByRole('button', { name: 'Set up on this Mac', exact: true }).click();
  await page.getByRole('button', { name: 'Install local services', exact: true }).click();
  await page.evaluate(() => window.__fixture.renderState({
    mode: 'local', phaseKey: 'error', error: true, running: false, ready: false,
    status: "Lemma cannot connect to its local services. In System Settings > Privacy & Security > Local Network, check that Lemma is allowed, then return here and choose Try again. macOS requires this access to reach Lemma's private virtual machine on this Mac. If access is already allowed, restart Lemma and check any VPN or firewall rules. Your local data is preserved; a factory reset is not needed for this connection error.",
  }));
  await page.getByRole('button', { name: 'Try again', exact: true }).scrollIntoViewIfNeeded();
  const bounds = await page.getByRole('button', { name: 'Try again', exact: true }).boundingBox();
  assert.ok(bounds.y >= 0 && bounds.y + bounds.height <= 520, 'retry stays inside the window');
  assert.equal(await page.getByRole('button', { name: 'Reset local data', exact: true }).isVisible(), false);
  assert.equal(await page.getByRole('button', { name: 'Start over', exact: true }).isVisible(), false);
  await page.getByRole('button', { name: 'Try again', exact: true }).click();
  assert.deepEqual((await deploymentCalls(page)).map(call => call.command), ['set_connection_mode', 'start']);
});

/// Reduced motion does not pay for an animation it will never see.
///
/// three.js is 356 KB of JavaScript, and it was imported at the top of the
/// splash's module — so it was fetched and parsed before anything else in that
/// file ran, on the one screen whose whole job is to appear immediately. The
/// check that decides whether an orb is drawn at all comes after it, which
/// means someone who had told their computer they do not want motion paid the
/// entire cost for nothing.
test('the bars are Lemma here, so the orb is never drawn even with motion allowed', async t => {
  const requests = [];
  const page = await onboarding(t, {
    requests,
    reducedMotion: 'no-preference',
    initialState: { mode: 'local', phaseKey: 'boot', running: true },
  });
  await page.locator('#line').waitFor();
  assert.equal(await page.locator('.run-side .way__bars').isVisible(), true);
  assert.equal(await page.locator('#orb').isVisible(), false);
  assert.deepEqual(requests.filter(url => url.includes('three.module')), []);
  assert.equal(await page.locator('#orb canvas').count(), 0);
});

test('reduced motion never fetches the animation library', async t => {
  const requests = [];
  const page = await onboarding(t, {
    requests,
    initialState: { mode: 'local', phaseKey: 'boot', running: true },
  });
  await page.locator('#line').waitFor();

  assert.deepEqual(
    requests.filter(url => url.includes('three.module')),
    [],
    'the splash asked for an animation library it had already decided not to use',
  );
  // And the page is not merely quiet: it did load, and it did decide against
  // the orb, so the absence above is a decision rather than a page that never
  // got started.
  assert.equal(await page.locator('#orb canvas').count(), 0);
  assert.ok(requests.some(url => url.includes('/index.html')), 'the splash loaded');
});
