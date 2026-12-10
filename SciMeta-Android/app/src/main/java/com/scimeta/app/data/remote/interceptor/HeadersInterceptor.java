package com.scimeta.app.data.remote.interceptor;

import androidx.annotation.NonNull;

import java.io.IOException;

import okhttp3.Interceptor;
import okhttp3.Request;
import okhttp3.Response;

/**
 * Тұрақты header-лар.
 * Content-Type ҚОЙЫЛМАЙДЫ — multipart үшін OkHttp өзі boundary қосады.
 */
public class HeadersInterceptor implements Interceptor {

    @NonNull
    @Override
    public Response intercept(@NonNull Chain chain) throws IOException {
        Request original = chain.request();
        Request request = original.newBuilder()
                .header("Accept", "application/json")
                .header("Connection", "keep-alive")
                .header("X-Client", "SciMeta-Android")
                .build();
        return chain.proceed(request);
    }
}