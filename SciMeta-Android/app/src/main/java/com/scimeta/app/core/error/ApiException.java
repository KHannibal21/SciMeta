package com.scimeta.app.core.error;

/** HTTP / желі қатесінің бірыңғай типі. */
public class ApiException extends Exception {

    public final int status;
    public final boolean retryable;

    public ApiException(int status, String message, boolean retryable) {
        super(message);
        this.status = status;
        this.retryable = retryable;
    }

    public static ApiException network(String message) {
        return new ApiException(0, message, true);
    }

    public static ApiException timeout(int seconds) {
        return new ApiException(0, "timeout:" + seconds, true);
    }
}