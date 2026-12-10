package com.scimeta.app.core.auth;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.util.Log;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.KeyStore;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/**
 * Токенді шифрлап сақтау (Android Keystore, AES-256/GCM).
 *
 * ТҮЗЕТУ: дешифрлау қатесі кезінде деректер ЖОЙЫЛМАЙДЫ.
 * Keystore уақытша қолжетімсіз болуы мүмкін (құрылғы жаңа жүктелген,
 * құлып ашылмаған, жад тапшы) — шифрланған блоб сақталады, келесі
 * әрекетте қайта оқылады. clear() ТЕК саналы шығуда шақырылады.
 *
 * Email/аты ашық prefs-те де сақталады (құпия емес) — UI офлайн
 * режимде аккаунтты көрсете алады.
 */
public final class TokenStore {

    private static final String TAG = "SciMetaAuth";
    private static final String KEY_ALIAS = "scimeta_auth_key";
    private static final String PROVIDER = "AndroidKeyStore";
    private static final String TRANSFORM = "AES/GCM/NoPadding";
    private static final String PREFS = "scimeta.auth";

    private static final String K_TOKEN = "token";
    private static final String K_USER = "user";
    private static final String K_EXPIRES = "expires";
    private static final String K_EMAIL = "email_plain";
    private static final String K_NAME = "name_plain";

    private static final int IV_BYTES = 12;
    private static final int TAG_BITS = 128;

    private final SharedPreferences prefs;

    public TokenStore(Context context) {
        this.prefs = context.getApplicationContext()
                .getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    // ------------------------------------------------------------------
    // Keystore
    // ------------------------------------------------------------------

    private SecretKey key() throws GeneralSecurityException, IOException {
        KeyStore store = KeyStore.getInstance(PROVIDER);
        store.load(null);
        KeyStore.Entry entry = store.getEntry(KEY_ALIAS, null);
        if (entry instanceof KeyStore.SecretKeyEntry) {
            return ((KeyStore.SecretKeyEntry) entry).getSecretKey();
        }
        KeyGenerator generator = KeyGenerator.getInstance(
                KeyProperties.KEY_ALGORITHM_AES, PROVIDER);
        generator.init(new KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setRandomizedEncryptionRequired(true)
                .build());
        return generator.generateKey();
    }

    private String encrypt(String plain) {
        if (plain == null || plain.isEmpty()) return null;
        try {
            Cipher cipher = Cipher.getInstance(TRANSFORM);
            cipher.init(Cipher.ENCRYPT_MODE, key());
            byte[] iv = cipher.getIV();
            byte[] cipherText = cipher.doFinal(plain.getBytes(StandardCharsets.UTF_8));
            byte[] out = new byte[iv.length + cipherText.length];
            System.arraycopy(iv, 0, out, 0, iv.length);
            System.arraycopy(cipherText, 0, out, iv.length, cipherText.length);
            return Base64.encodeToString(out, Base64.NO_WRAP);
        } catch (Exception exc) {
            Log.e(TAG, "Шифрлау сәтсіз", exc);
            return null;
        }
    }

    /** Қате кезінде null қайтарады, бірақ ДЕРЕКТЕРДІ ЖОЙМАЙДЫ. */
    private String decrypt(String stored) {
        if (stored == null || stored.isEmpty()) return null;
        try {
            byte[] raw = Base64.decode(stored, Base64.NO_WRAP);
            if (raw.length <= IV_BYTES) return null;
            byte[] iv = new byte[IV_BYTES];
            System.arraycopy(raw, 0, iv, 0, IV_BYTES);
            Cipher cipher = Cipher.getInstance(TRANSFORM);
            cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(TAG_BITS, iv));
            byte[] plain = cipher.doFinal(raw, IV_BYTES, raw.length - IV_BYTES);
            return new String(plain, StandardCharsets.UTF_8);
        } catch (Exception exc) {
            Log.w(TAG, "Дешифрлау уақытша сәтсіз — блоб сақталды, қайта оқылады");
            return null;
        }
    }

    // ------------------------------------------------------------------
    // API
    // ------------------------------------------------------------------

    public void save(String token, String userJson, String expiresAt,
                     String email, String displayName) {
        String encToken = encrypt(token);
        if (encToken == null) return;
        prefs.edit()
                .putString(K_TOKEN, encToken)
                .putString(K_USER, encrypt(userJson))
                .putString(K_EXPIRES, encrypt(expiresAt))
                .putString(K_EMAIL, email == null ? "" : email)
                .putString(K_NAME, displayName == null ? "" : displayName)
                .apply();
    }

    public String token() {
        return decrypt(prefs.getString(K_TOKEN, null));
    }

    public String userJson() {
        return decrypt(prefs.getString(K_USER, null));
    }

    public String expiresAt() {
        return decrypt(prefs.getString(K_EXPIRES, null));
    }

    /** Сессия блогы бар ма — дешифрлаусыз. Офлайн кіру үшін. */
    public boolean hasStoredSession() {
        return prefs.contains(K_TOKEN);
    }

    public String cachedEmail() {
        return prefs.getString(K_EMAIL, "");
    }

    public String cachedName() {
        return prefs.getString(K_NAME, "");
    }

    public boolean hasToken() {
        String value = token();
        return value != null && !value.isEmpty();
    }

    /** ТЕК саналы шығу / сервер токенді жарамсыз деп растағанда. */
    public void clear() {
        prefs.edit().clear().apply();
    }
}