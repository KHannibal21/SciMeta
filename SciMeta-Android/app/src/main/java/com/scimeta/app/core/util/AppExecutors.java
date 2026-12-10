package com.scimeta.app.core.util;

import android.os.Handler;
import android.os.Looper;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

/**
 * Ағын саясаты:
 *   io()      — дерекқор жазбалары, FIFO бір ағын (тәртіп сақталады)
 *   network() — желілік жұмыс, параллель
 *   main()    — UI жаңартулары
 *
 * ЕСКЕРТУ: бұл жалғыз нұсқа. core/executors/ пакеті жойылуы керек.
 */
public final class AppExecutors {

    private static final ExecutorService DISK = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "scimeta-disk");
        t.setPriority(Thread.NORM_PRIORITY - 1);
        return t;
    });

    private static final ExecutorService COMPUTE = Executors.newFixedThreadPool(2, r -> {
        Thread t = new Thread(r, "scimeta-compute");
        t.setPriority(Thread.NORM_PRIORITY - 2);
        return t;
    });

    private static final ExecutorService NETWORK = new ThreadPoolExecutor(
            2, 4, 30L, TimeUnit.SECONDS,
            new LinkedBlockingQueue<>(64),
            r -> new Thread(r, "scimeta-net"));

    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    private AppExecutors() { }

    public static void io(Runnable r) {
        DISK.execute(r);
    }

    /** PDF рендер, мәтін оқу сияқты CPU жұмыстары. */
    public static void compute(Runnable r) {
        COMPUTE.execute(r);
    }

    public static void network(Runnable r) {
        NETWORK.execute(r);
    }

    public static void main(Runnable r) {
        if (Looper.myLooper() == Looper.getMainLooper()) r.run();
        else MAIN.post(r);
    }
}