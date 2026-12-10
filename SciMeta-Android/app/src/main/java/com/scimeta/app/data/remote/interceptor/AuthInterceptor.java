package com.scimeta.app.data.remote.interceptor;

import android.content.Context;
import android.util.Log;

import androidx.annotation.NonNull;

import com.scimeta.app.core.auth.AuthSession;

import java.io.IOException;

import okhttp3.Interceptor;
import okhttp3.Request;
import okhttp3.Response;

/**
 * Bearer токенін қосады.
 *
 * ТҮЗЕТУ: шығу ТЕК сервер «TOKEN_INVALID» деп нақты айтқанда.
 * Captive portal / прокси 401-і немесе желі қатесі аккаунттан шығармайды.
 */
public class AuthInterceptor implements Interceptor {

    private static final String TAG = "SciMetaAuth";
    private final Context app;

    public AuthInterceptor(Context context) {
        this.app = context.getApplicationContext();
    }

    @NonNull
    @Override
    public Response intercept(@NonNull Chain chain) throws IOException {
        Request original = chain.request();
        String path = original.url().encodedPath();
        boolean authEndpoint = path.endsWith("/auth/login")
                || path.endsWith("/auth/register");

        Request.Builder builder = original.newBuilder();
        String token = AuthSession.get(app).token();
        if (token != null && !token.isEmpty() && original.header("Authorization") == null) {
            builder.header("Authorization", "Bearer " + token);
        }

        Response response = chain.proceed(builder.build());

        if (response.code() == 401 && !authEndpoint) {
            boolean confirmed = false;
            try {
                String body = response.peekBody(4096L).string();
                confirmed = body != null && body.contains("TOKEN_INVALID");
            } catch (Exception exc) {
                Log.w(TAG, "401 денесін оқу сәтсіз — шығу жасалмайды");
            }
            if (confirmed) {
                Log.i(TAG, "Сервер токенді жарамсыз деп растады → шығу");
                AuthSession.get(app).signOut();
            } else {
                Log.i(TAG, "401 серверден емес (портал/прокси?) — сессия сақталды");
            }
        }
        return response;
    }
}