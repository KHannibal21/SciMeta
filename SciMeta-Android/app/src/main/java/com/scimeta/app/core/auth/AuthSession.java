package com.scimeta.app.core.auth;

import android.content.Context;
import android.util.Log;

import androidx.lifecycle.LiveData;
import androidx.lifecycle.MutableLiveData;

import com.google.gson.Gson;
import com.scimeta.app.core.util.AppExecutors;
import com.scimeta.app.data.remote.dto.UserDto;

/**
 * Ағымдағы сессия.
 *
 * ТҮЗЕТУ:
 *   • token() өзін-өзі қалпына келтіреді — Keystore уақытша құласа,
 *     келесі шақыруда қайта оқиды (бұрын процесс соңына дейін null қалатын)
 *   • hasSession() — дешифрлаусыз тексеру, офлайн кіруге мүмкіндік береді
 *   • signOut() ТЕК саналы шығу немесе сервер растаған TOKEN_INVALID
 */
public final class AuthSession {

    private static final String TAG = "SciMetaAuth";
    private static volatile AuthSession instance;

    private final TokenStore store;
    private final Gson gson = new Gson();
    private final MutableLiveData<Boolean> loggedOut = new MutableLiveData<>(false);

    private volatile UserDto user;
    private volatile String token;

    private AuthSession(Context context) {
        this.store = new TokenStore(context);
        this.token = store.token();
        restoreUser();
    }

    private void restoreUser() {
        String json = store.userJson();
        if (json != null) {
            try {
                this.user = gson.fromJson(json, UserDto.class);
                return;
            } catch (Exception ignored) {
                // құласты — ашық кэштен көрсетеміз
            }
        }
        String email = store.cachedEmail();
        if (email != null && !email.isEmpty()) {
            UserDto fallback = new UserDto();
            fallback.email = email;
            fallback.displayName = store.cachedName();
            this.user = fallback;
        }
    }

    public static AuthSession get(Context context) {
        if (instance == null) {
            synchronized (AuthSession.class) {
                if (instance == null) instance = new AuthSession(context);
            }
        }
        return instance;
    }

    /** Өзін-өзі қалпына келтіру: null болса, қайта оқимыз. */
    public String token() {
        if ((token == null || token.isEmpty()) && store.hasStoredSession()) {
            token = store.token();
            if (token != null && user == null) restoreUser();
        }
        return token;
    }

    public boolean isAuthenticated() {
        String value = token();
        return value != null && !value.isEmpty();
    }

    /** Сессия сақталған ба (токен әлі оқылмаса да). Офлайн режим үшін. */
    public boolean hasSession() {
        return store.hasStoredSession();
    }

    public UserDto user() {
        if (user == null) restoreUser();
        return user;
    }

    public String email() {
        UserDto u = user();
        if (u != null && u.email != null && !u.email.isEmpty()) return u.email;
        String cached = store.cachedEmail();
        return cached == null ? "" : cached;
    }

    public void signIn(String newToken, UserDto newUser, String expiresAt) {
        this.token = newToken;
        this.user = newUser;
        store.save(newToken, gson.toJson(newUser), expiresAt,
                newUser != null ? newUser.email : "",
                newUser != null ? newUser.displayName : "");
        AppExecutors.main(() -> loggedOut.setValue(false));
    }

    /** Профиль жаңартылды — токен сол күйінде қалады. */
    public void updateUser(UserDto newUser) {
        if (newUser == null) return;
        this.user = newUser;
        String current = token();
        if (current != null && !current.isEmpty()) {
            store.save(current, gson.toJson(newUser), store.expiresAt(),
                    newUser.email, newUser.displayName);
        }
    }

    /** Саналы шығу. Желі қатесінде ШАҚЫРЫЛМАЙДЫ. */
    public void signOut() {
        Log.i(TAG, "signOut: сессия жабылды");
        this.token = null;
        this.user = null;
        store.clear();
        AppExecutors.main(() -> loggedOut.setValue(true));
    }

    public LiveData<Boolean> loggedOutEvent() {
        return loggedOut;
    }

    public void consumeLogout() {
        loggedOut.setValue(false);
    }
}