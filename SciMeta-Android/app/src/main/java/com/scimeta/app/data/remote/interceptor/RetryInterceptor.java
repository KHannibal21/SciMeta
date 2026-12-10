package com.scimeta.app.data.remote.interceptor;

import androidx.annotation.NonNull;

import java.io.IOException;
import java.io.InterruptedIOException;
import java.util.Random;

import okhttp3.Interceptor;
import okhttp3.Request;
import okhttp3.Response;

/** Transient қателерде exponential backoff + jitter. */
public class RetryInterceptor implements Interceptor {

    private final int maxAttempts;
    private final long baseDelayMs;
    private final Random random = new Random();

    public RetryInterceptor(int maxAttempts, long baseDelayMs) {
        this.maxAttempts = Math.max(1, maxAttempts);
        this.baseDelayMs = Math.max(50L, baseDelayMs);
    }

    @NonNull
    @Override
    public Response intercept(@NonNull Chain chain) throws IOException {
        Request request = chain.request();
        IOException lastError = null;
        Response response = null;

        for (int attempt = 1; attempt <= maxAttempts; attempt++) {
            if (response != null) {
                response.close();
                response = null;
            }
            lastError = null;

            try {
                response = chain.proceed(request);
                if (!shouldRetryStatus(response.code()) || attempt == maxAttempts) {
                    return response;
                }
            } catch (InterruptedIOException e) {
                if (Thread.currentThread().isInterrupted()) throw e;
                lastError = e;
                if (attempt == maxAttempts) throw e;
            } catch (IOException e) {
                lastError = e;
                if (attempt == maxAttempts) throw e;
            }

            long delay = (long) (baseDelayMs * Math.pow(2, attempt - 1));
            long jitter = (long) (random.nextDouble() * baseDelayMs);
            try {
                Thread.sleep(Math.min(delay + jitter, 15_000L));
            } catch (InterruptedException ie) {
                Thread.currentThread().interrupt();
                if (response != null) return response;
                throw new InterruptedIOException("retry interrupted");
            }
        }

        if (response != null) return response;
        throw lastError != null ? lastError : new IOException("request failed");
    }

    private static boolean shouldRetryStatus(int code) {
        return code == 429 || code == 502 || code == 503 || code == 504;
    }
}