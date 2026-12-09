/** `work`, or a rejection once `ms` pass without it settling. */
export function settlesWithin<T>(work: Promise<T>, ms: number): Promise<T> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    const late = new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error(`no answer within ${ms / 1000}s`)), ms);
    });
    return Promise.race([work, late]).finally(() => clearTimeout(timer));
}
