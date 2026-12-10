package com.scimeta.app.data;

/** Синхрондау күйі (UI көрсетеді). */
public class SyncState {

    public enum Phase { IDLE, RUNNING, DONE, ERROR, OFFLINE }

    public final Phase phase;
    public final int imported;
    public final int pushed;
    public final int pending;
    public final long at;
    public final String message;

    public SyncState(Phase phase, int imported, int pushed,
                     int pending, long at, String message) {
        this.phase = phase;
        this.imported = imported;
        this.pushed = pushed;
        this.pending = pending;
        this.at = at;
        this.message = message;
    }

    public static SyncState idle(int pending) {
        return new SyncState(Phase.IDLE, 0, 0, pending, 0L, null);
    }
}