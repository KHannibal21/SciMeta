package com.scimeta.app.core.net;

import android.content.Context;
import android.util.Log;

import com.scimeta.app.core.prefs.SettingsStore;
import com.scimeta.app.core.util.AppExecutors;

import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.NetworkInterface;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * Backend endpoint-ін автоматты табу.
 *
 * РЕТІ:
 *   1. Кэштелген resolved URL
 *   2. BuildConfig.API_BASE_URL (local.properties-тен)
 *   3. http://10.0.2.2:8000  (эмулятор → хост машина)
 *   4. http://127.0.0.1:8000 (adb reverse tcp:8000 tcp:8000)
 *   5. Телефонның ішкі желісін сканерлеу (x.y.z.1..254)
 *
 * forceScan=true → 1-4 қадамдар өткізіледі, тікелей сканерлеу.
 * Пайдаланушы IP енгізбейді — тек «Қайта сканерлеу» басады.
 *
 * ТЕК жергілікті (private) желіде жұмыс істейді: 10/8, 172.16/12, 192.168/16.
 */
public final class EndpointResolver {

    private static final String TAG = "SciMetaNet";

    private static final int PORT = 8000;
    private static final String HEALTH_PATH = "/health";

    private static final int PROBE_TIMEOUT_MS = 700;
    private static final int SCAN_THREADS = 32;
    private static final int MAX_SUBNETS = 2;
    private static final int SCAN_WAIT_SECONDS = 12;

    /** UI-ға нәтиже main thread-те қайтарылады. */
    public interface Listener {
        void onResolved(String url);

        void onFailed();
    }

    /** Жылдам probe-клиент: ұзақ таймауттармен sharedClient қолданбаймыз. */
    private static final OkHttpClient PROBE = new OkHttpClient.Builder()
            .connectTimeout(PROBE_TIMEOUT_MS, TimeUnit.MILLISECONDS)
            .readTimeout(PROBE_TIMEOUT_MS, TimeUnit.MILLISECONDS)
            .writeTimeout(PROBE_TIMEOUT_MS, TimeUnit.MILLISECONDS)
            .retryOnConnectionFailure(false)
            .followRedirects(false)
            .build();

    private EndpointResolver() { }

    // ==================================================================
    // Публичный API
    // ==================================================================

    public static void resolve(Context ctx, Listener listener) {
        resolve(ctx, false, listener);
    }

    /**
     * @param forceScan true → кэш тазаланады, кандидаттар өткізіледі, желі сканерленеді
     */
    public static void resolve(Context ctx, boolean forceScan, Listener listener) {
        if (ctx == null || listener == null) return;
        final Context app = ctx.getApplicationContext();

        AppExecutors.network(() -> {
            SettingsStore settings = new SettingsStore(app);

            if (!forceScan) {
                Set<String> candidates = new LinkedHashSet<>();
                add(candidates, settings.getResolvedUrl());
                add(candidates, settings.getServerUrl());
                add(candidates, "http://10.0.2.2:" + PORT);
                add(candidates, "http://127.0.0.1:" + PORT);

                for (String url : candidates) {
                    if (probe(url)) {
                        save(app, url, listener);
                        return;
                    }
                }
                Log.i(TAG, "Кандидаттар сәтсіз — желіні сканерлеу...");
            } else {
                settings.clearResolvedUrl();
                Log.i(TAG, "Мәжбүрлі сканерлеу...");
            }

            String found = scanSubnets();
            if (found != null) {
                save(app, found, listener);
                return;
            }

            // Сканерлеу сәтсіз — ескі кэшті қайтаруға тырысамыз
            if (!forceScan) {
                String cached = normalize(settings.getResolvedUrl());
                if (cached != null && probe(cached)) {
                    save(app, cached, listener);
                    return;
                }
            }

            Log.w(TAG, "Backend табылмады");
            AppExecutors.main(listener::onFailed);
        });
    }

    /** Ағымдағы белсенді endpoint (кэш немесе әдепкі). UI көрсету үшін. */
    public static String currentUrl(Context ctx) {
        SettingsStore settings = new SettingsStore(ctx);
        String resolved = normalize(settings.getResolvedUrl());
        if (resolved != null) return resolved;
        String configured = normalize(settings.getServerUrl());
        return configured != null ? configured : "http://10.0.2.2:" + PORT;
    }

    /** Кэшті тазалау (endpoint өзгергенін білгенде). */
    public static void clearCache(Context ctx) {
        new SettingsStore(ctx).clearResolvedUrl();
    }

    /** Бір URL-ды синхронды тексеру. НЕ main thread-тен шақырыңыз. */
    public static boolean probe(String baseUrl) {
        String normalized = normalize(baseUrl);
        if (normalized == null) return false;
        Request request = new Request.Builder()
                .url(normalized + HEALTH_PATH)
                .get()
                .build();
        try (Response response = PROBE.newCall(request).execute()) {
            return response.code() == 200;
        } catch (Exception e) {
            return false;
        }
    }

    // ==================================================================
    // Ішкі логика
    // ==================================================================

    private static void save(Context app, String url, Listener listener) {
        String normalized = normalize(url);
        if (normalized == null) {
            AppExecutors.main(listener::onFailed);
            return;
        }
        new SettingsStore(app).setResolvedUrl(normalized);
        Log.i(TAG, "Backend табылды: " + normalized);
        AppExecutors.main(() -> listener.onResolved(normalized));
    }

    private static void add(Set<String> set, String url) {
        String normalized = normalize(url);
        if (normalized != null) set.add(normalized);
    }

    private static String normalize(String url) {
        if (url == null) return null;
        String out = url.trim();
        if (out.isEmpty()) return null;
        if (!out.startsWith("http://") && !out.startsWith("https://")) return null;
        while (out.endsWith("/")) out = out.substring(0, out.length() - 1);
        return out.isEmpty() ? null : out;
    }

    /** Телефонның private IPv4 префикстері (мысалы "192.168.0"). */
    private static List<String> localPrefixes() {
        List<String> out = new ArrayList<>();
        try {
            List<NetworkInterface> interfaces =
                    Collections.list(NetworkInterface.getNetworkInterfaces());
            for (NetworkInterface ni : interfaces) {
                if (!ni.isUp() || ni.isLoopback() || ni.isVirtual()) continue;
                for (InetAddress addr : Collections.list(ni.getInetAddresses())) {
                    if (!(addr instanceof Inet4Address)) continue;
                    if (!addr.isSiteLocalAddress()) continue;
                    String ip = addr.getHostAddress();
                    if (ip == null) continue;
                    int last = ip.lastIndexOf('.');
                    if (last <= 0) continue;
                    String prefix = ip.substring(0, last);
                    if (!out.contains(prefix)) out.add(prefix);
                    if (out.size() >= MAX_SUBNETS) return out;
                }
            }
        } catch (Exception e) {
            Log.w(TAG, "Желі интерфейстерін оқу сәтсіз: " + e.getMessage());
        }
        return out;
    }

    /** Бір немесе екі /24 ішкі желісін параллель сканерлеу. */
    private static String scanSubnets() {
        List<String> prefixes = localPrefixes();
        if (prefixes.isEmpty()) {
            Log.w(TAG, "Жергілікті желі табылмады");
            return null;
        }

        ExecutorService pool = Executors.newFixedThreadPool(SCAN_THREADS, r -> {
            Thread t = new Thread(r, "scimeta-scan");
            t.setPriority(Thread.NORM_PRIORITY - 1);
            return t;
        });
        AtomicReference<String> found = new AtomicReference<>(null);

        try {
            for (String prefix : prefixes) {
                if (found.get() != null) break;
                Log.i(TAG, "Сканерлеу: " + prefix + ".1-254");
                CountDownLatch latch = new CountDownLatch(254);

                for (int host = 1; host <= 254; host++) {
                    final String url = "http://" + prefix + "." + host + ":" + PORT;
                    pool.execute(() -> {
                        try {
                            if (found.get() == null && probe(url)) {
                                found.compareAndSet(null, url);
                            }
                        } finally {
                            latch.countDown();
                        }
                    });
                }

                boolean finished = latch.await(SCAN_WAIT_SECONDS, TimeUnit.SECONDS);
                if (!finished) {
                    Log.w(TAG, "Сканерлеу таймаут: " + prefix + ".0/24");
                }
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } finally {
            pool.shutdownNow();
        }

        return found.get();
    }
}