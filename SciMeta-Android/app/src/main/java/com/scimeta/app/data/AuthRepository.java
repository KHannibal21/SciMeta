package com.scimeta.app.data;

import android.content.Context;

import androidx.annotation.NonNull;

import com.scimeta.app.R;
import com.scimeta.app.core.auth.AuthSession;
import com.scimeta.app.core.error.ErrorMapper;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.core.util.Callback;
import com.scimeta.app.data.remote.RetrofitClient;
import com.scimeta.app.data.remote.dto.AuthResponseDto;
import com.scimeta.app.data.remote.dto.ChangePasswordDto;
import com.scimeta.app.data.remote.dto.LoginRequestDto;
import com.scimeta.app.data.remote.dto.LogoutResponseDto;
import com.scimeta.app.data.remote.dto.ProfilePatchDto;
import com.scimeta.app.data.remote.dto.RegisterRequestDto;
import com.scimeta.app.data.remote.dto.UserDto;

import retrofit2.Call;
import retrofit2.Response;

/** Тіркелу / кіру / шығу / құпиясөз. */
public final class AuthRepository {

    private static volatile AuthRepository instance;

    private final Context app;
    private final AuthSession session;

    private AuthRepository(Context context) {
        this.app = context.getApplicationContext();
        this.session = AuthSession.get(app);
    }

    public static AuthRepository get(Context context) {
        if (instance == null) {
            synchronized (AuthRepository.class) {
                if (instance == null) instance = new AuthRepository(context);
            }
        }
        return instance;
    }

    public void register(String email, String password, String name,
                         Callback<UserDto> cb) {
        RetrofitClient.api(app)
                .register(new RegisterRequestDto(email, password, name))
                .enqueue(new AuthCallback(cb));
    }

    public void login(String email, String password, Callback<UserDto> cb) {
        RetrofitClient.api(app)
                .login(new LoginRequestDto(email, password))
                .enqueue(new AuthCallback(cb));
    }

    /** Сервердегі сессияны жауып, жергілікті токенді жояды. */
    public void logout(Runnable onDone) {
        if (!session.isAuthenticated()) {
            session.signOut();
            AppExecutors.main(onDone);
            return;
        }
        RetrofitClient.api(app).logout().enqueue(new retrofit2.Callback<LogoutResponseDto>() {
            @Override
            public void onResponse(@NonNull Call<LogoutResponseDto> call,
                                   @NonNull Response<LogoutResponseDto> response) {
                session.signOut();
                AppExecutors.main(onDone);
            }

            @Override
            public void onFailure(@NonNull Call<LogoutResponseDto> call,
                                  @NonNull Throwable t) {
                session.signOut();
                AppExecutors.main(onDone);
            }
        });
    }

    public void changePassword(String oldPassword, String newPassword,
                               Callback<String> cb) {
        RetrofitClient.api(app)
                .changePassword(new ChangePasswordDto(oldPassword, newPassword))
                .enqueue(new retrofit2.Callback<LogoutResponseDto>() {
                    @Override
                    public void onResponse(@NonNull Call<LogoutResponseDto> call,
                                           @NonNull Response<LogoutResponseDto> response) {
                        if (response.isSuccessful() && response.body() != null) {
                            final String message = response.body().message;
                            session.signOut();
                            AppExecutors.main(() -> cb.onSuccess(message));
                        } else {
                            final String error = ErrorMapper.fromHttp(response).getMessage();
                            AppExecutors.main(() -> cb.onError(error));
                        }
                    }

                    @Override
                    public void onFailure(@NonNull Call<LogoutResponseDto> call,
                                          @NonNull Throwable t) {
                        final String error = ErrorMapper.fromThrowable(app, t).getMessage();
                        AppExecutors.main(() -> cb.onError(error));
                    }
                });
    }

    /** Атын / email-ді өзгерту. Сессия сақталады, токен жаңармайды. */
    public void updateProfile(String displayName, String email, String currentPassword,
                              Callback<UserDto> cb) {
        RetrofitClient.api(app)
                .updateProfile(new ProfilePatchDto(displayName, email, currentPassword))
                .enqueue(new retrofit2.Callback<UserDto>() {
                    @Override
                    public void onResponse(@NonNull Call<UserDto> call,
                                           @NonNull Response<UserDto> response) {
                        if (response.isSuccessful() && response.body() != null) {
                            final UserDto updated = response.body();
                            session.updateUser(updated);
                            AppExecutors.main(() -> cb.onSuccess(updated));
                        } else {
                            final String error = ErrorMapper.fromHttp(response).getMessage();
                            AppExecutors.main(() -> cb.onError(error));
                        }
                    }

                    @Override
                    public void onFailure(@NonNull Call<UserDto> call, @NonNull Throwable t) {
                        final String error = ErrorMapper.fromThrowable(app, t).getMessage();
                        AppExecutors.main(() -> cb.onError(error));
                    }
                });
    }

    private final class AuthCallback implements retrofit2.Callback<AuthResponseDto> {

        private final Callback<UserDto> delegate;

        AuthCallback(Callback<UserDto> delegate) {
            this.delegate = delegate;
        }

        @Override
        public void onResponse(@NonNull Call<AuthResponseDto> call,
                               @NonNull Response<AuthResponseDto> response) {
            if (response.isSuccessful() && response.body() != null
                    && response.body().token != null) {
                AuthResponseDto body = response.body();
                session.signIn(body.token, body.user, body.expiresAt);
                AppExecutors.main(() -> delegate.onSuccess(body.user));
            } else {
                final String error = ErrorMapper.fromHttp(response).getMessage();
                AppExecutors.main(() -> delegate.onError(error));
            }
        }

        @Override
        public void onFailure(@NonNull Call<AuthResponseDto> call, @NonNull Throwable t) {
            final String error = ErrorMapper.fromThrowable(app, t).getMessage();
            AppExecutors.main(() -> delegate.onError(error));
        }
    }
}