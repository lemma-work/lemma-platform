/* generated using openapi-typescript-codegen -- do not edit */
/* istanbul ignore file */
/* tslint:disable */
/* eslint-disable */
import type { GitCredentialsRequest } from './GitCredentialsRequest.js';
import type { TerminalSizeModel } from './TerminalSizeModel.js';
export type StartProcessRequest = {
    command: string;
    /**
     * Inside the machine's home: absolute, `~/...`, or relative to ~/lemma. Defaults to ~/lemma.
     */
    cwd?: (string | null);
    env?: Record<string, string>;
    /**
     * Let `git` and `gh` in this process use a pod connector's GitHub credential, as the caller. Held in a directory of the process's own and removed when it ends; a service restarted after a pause gets a fresh one.
     */
    git_credentials?: (GitCredentialsRequest | null);
    /**
     * With `service`: start it again after a pause.
     */
    restart_on_resume?: boolean;
    /**
     * Stop it when this run ends (pod machines tag agent work this way).
     */
    run_id?: (string | null);
    /**
     * Run as a named service: not stopped when the run that started it ends, listed under Processes as a service. It keeps the machine awake only while it produces output (MACHINE_SERVICE_IDLE_SECONDS).
     */
    service?: (string | null);
    /**
     * How long it may run. Capped at the machine's process lifetime.
     */
    timeout_seconds?: (number | null);
    /**
     * Run in a terminal of this size (for a shell).
     */
    tty?: (TerminalSizeModel | null);
};
