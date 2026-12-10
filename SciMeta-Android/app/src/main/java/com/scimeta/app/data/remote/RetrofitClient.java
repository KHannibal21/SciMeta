package com.scimeta.app.data.remote;

import android.content.Context;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.scimeta.app.BuildConfig;
import com.scimeta.app.core.net.EndpointInterceptor;
import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.data.remote.api.SciMetaApi;
import com.scimeta.app.data.remote.interceptor.AuthInterceptor;
import com.scimeta.app.data.remote.interceptor.HeadersInterceptor;
import com.scimeta.app.data.remote.interceptor.RetryInterceptor;

import java.util.concurrent.TimeUnit;

import okhttp3.OkHttpClient;
import okhttp3.logging.HttpLoggingInterceptor;
import retrofit2.Retrofit;
import retrofit2.converter.gson.GsonConverterFactory;
import retrofit2.converter.scalars.ScalarsConverterFactory;

/**
 * Base URL ауысса — клиент қайта құрылады.
 * EndpointInterceptor ең сыртқы қабат: URL-ді түзетеді және қате кезінде
 * қайта сканерлеуді іске қосады (Retry-дан кейін).
 */
public final class RetrofitClient {

    private static volatile SciMetaApi api;
    private static volatile String cachedBaseUrl;
    private static volatile OkHttpClient sharedClient;

    private RetrofitClient() { }

    public static SciMetaApi api(Context context) {
        Context app = context.getApplicationContext();
        String base = normalize(effectiveBaseUrl(app));
        if (api == null || !base.equals(cachedBaseUrl)) {
            synchronized (RetrofitClient.class) {
                if (api == null || !base.equals(cachedBaseUrl)) {
                    api = build(base, app);
                    cachedBaseUrl = base;
                }
            }
        }
        return api;
    }

    public static void invalidate() {
        synchronized (RetrofitClient.class) {
            api = null;
            cachedBaseUrl = null;
        }
    }

    private static String effectiveBaseUrl(Context context) {
        SettingsStore settings = new SettingsStore(context);
        String resolved = settings.getResolvedUrl();
        return (resolved != null && !resolved.trim().isEmpty())
                ? resolved : settings.getServerUrl();
    }

    public static String normalize(String url) {
        String out = (url == null || url.trim().isEmpty())
                ? BuildConfig.API_BASE_URL : url.trim();
        while (out.endsWith("/")) out = out.substring(0, out.length() - 1);
        return out + "/";
    }

    private static SciMetaApi build(String baseUrl, Context context) {
        Gson gson = new GsonBuilder().disableHtmlEscaping().setLenient().create();
        return new Retrofit.Builder()
                .baseUrl(baseUrl)
                .client(client(context))
                .addConverterFactory(ScalarsConverterFactory.create())
                .addConverterFactory(GsonConverterFactory.create(gson))
                .build()
                .create(SciMetaApi.class);
    }

    private static OkHttpClient client(Context context) {
        if (sharedClient == null) {
            synchronized (RetrofitClient.class) {
                if (sharedClient == null) {
                    OkHttpClient.Builder builder = new OkHttpClient.Builder()
                            .connectTimeout(15, TimeUnit.SECONDS)
                            .readTimeout(180, TimeUnit.SECONDS)
                            .writeTimeout(300, TimeUnit.SECONDS)
                            .callTimeout(0, TimeUnit.SECONDS)
                            .retryOnConnectionFailure(true)
                            // Endpoint — ең сыртқы: URL түзету + қалпына келтіру
                            .addInterceptor(new EndpointInterceptor(context))
                            .addInterceptor(new HeadersInterceptor())
                            .addInterceptor(new AuthInterceptor(context))
                            .addInterceptor(new RetryInterceptor(3, 800L));

                    if (BuildConfig.HTTP_LOGGING) {
                        HttpLoggingInterceptor log = new HttpLoggingInterceptor();
                        log.setLevel(HttpLoggingInterceptor.Level.BASIC);
                        log.redactHeader("Authorization");
                        builder.addInterceptor(log);
                    }
                    sharedClient = builder.build();
                }
            }
        }
        return sharedClient;
    }
}