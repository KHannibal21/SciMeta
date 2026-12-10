package com.scimeta.app.core.net;

import android.content.Context;
import android.util.Log;

import androidx.annotation.NonNull;

import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.data.remote.RetrofitClient;

import java.io.IOException;
import java.util.concurrent.atomic.AtomicLong;

import okhttp3.HttpUrl;
import okhttp3.Interceptor;
import okhttp3.Request;
import okhttp3.Response;

/**
 * Endpoint-ті өзін-өзі түзететін interceptor.
 *
 * 1. Әр сұраныстың host/port-ын АҒЫМДАҒЫ resolved URL-ге ауыстырады.
 *    Retrofit-тің кэштелген baseUrl-і ескірсе де, сұраныс дұрыс адреске барады.
 * 2. Байланыс қатесінде кэшті тазалап, желіні қайта сканерлеуді іске қосады.
 *    Келесі сұраныс жаңа IP-ге барады.
 *
 * Шектеу: қайта сканерлеу 20 секундтан жиі емес (сұраныс көшіні болдырмау).
 */
public class EndpointInterceptor implements Interceptor {

    private static final String TAG = "SciMetaNet";
    private static final long COOLDOWN_MS = 20_000L;
    private static final AtomicLong LAST_RECOVERY = new AtomicLong(0L);

    private final Context app;

    public EndpointInterceptor(Context context) {
        this.app = context.getApplicationContext();
    }

    @NonNull
    @Override
    public Response intercept(@NonNull Chain chain) throws IOException {
        Request request = chain.request();

        String current = EndpointResolver.currentUrl(app);
        HttpUrl target = current == null ? null : HttpUrl.parse(current + "/");
        if (target != null
                && (!target.host().equals(request.url().host())
                || target.port() != request.url().port())) {
            HttpUrl rewritten = request.url().newBuilder()
                    .scheme(target.scheme())
                    .host(target.host())
                    .port(target.port())
                    .build();
            Log.i(TAG, "endpoint түзетілді: " + request.url().host()
                    + " → " + target.host());
            request = request.newBuilder().url(rewritten).build();
        }

        try {
            return chain.proceed(request);
        } catch (IOException exc) {
            maybeRecover(exc);
            throw exc;
        }
    }

    private void maybeRecover(IOException exc) {
        long now = System.currentTimeMillis();
        long last = LAST_RECOVERY.get();
        if (now - last < COOLDOWN_MS) return;
        if (!LAST_RECOVERY.compareAndSet(last, now)) return;

        Log.w(TAG, "Байланыс қатесі (" + exc.getClass().getSimpleName()
                + ") — endpoint кэші тазаланып, желі қайта сканерленеді");

        new SettingsStore(app).clearResolvedUrl();
        RetrofitClient.invalidate();

        EndpointResolver.resolve(app, true, new EndpointResolver.Listener() {
            @Override
            public void onResolved(String url) {
                Log.i(TAG, "Жаңа endpoint табылды: " + url);
                RetrofitClient.invalidate();
            }

            @Override
            public void onFailed() {
                Log.w(TAG, "Backend желіде табылмады");
            }
        });
    }
}