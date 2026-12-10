package com.scimeta.app.core.util;

/**
 * Асинхронды нәтиже келісімі. Шақыру main thread-те орындалады.
 * onError — default, сондықтан интерфейс функционалды (лямбдаға жарамды).
 */
@FunctionalInterface
public interface Callback<T> {

    void onSuccess(T value);

    default void onError(String message) {
        // Әдепкі: қатесді елемеу. Қажет болса — override етіңіз.
    }
}