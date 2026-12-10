package com.scimeta.app.data.remote;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import java.io.IOException;

import okhttp3.MediaType;
import okhttp3.RequestBody;
import okio.Buffer;
import okio.BufferedSink;
import okio.ForwardingSink;
import okio.Okio;

/**
 * Нақты байт прогресі. OkHttp әр write() шақыруын санайды,
 * сондықтан пайыз желіге шынайы жіберілген байттарға негізделеді.
 */
public class ProgressRequestBody extends RequestBody {

    public interface Listener {
        void onProgress(long sent, long total, int percent);
    }

    private final RequestBody delegate;
    private final Listener listener;

    public ProgressRequestBody(RequestBody delegate, Listener listener) {
        this.delegate = delegate;
        this.listener = listener;
    }

    @Nullable
    @Override
    public MediaType contentType() {
        return delegate.contentType();
    }

    @Override
    public long contentLength() throws IOException {
        return delegate.contentLength();
    }

    @Override
    public void writeTo(@NonNull BufferedSink sink) throws IOException {
        final long total = contentLength();

        BufferedSink countingSink = Okio.buffer(new ForwardingSink(sink) {
            private long sent = 0L;
            private int lastPercent = -1;

            @Override
            public void write(@NonNull Buffer source, long byteCount) throws IOException {
                super.write(source, byteCount);
                sent += byteCount;
                int percent = total > 0
                        ? (int) Math.min(100L, (sent * 100L) / total)
                        : 0;
                if (percent != lastPercent) {
                    lastPercent = percent;
                    if (listener != null) listener.onProgress(sent, total, percent);
                }
            }
        });

        delegate.writeTo(countingSink);
        countingSink.flush();

        if (listener != null) listener.onProgress(total, total, 100);
    }
}