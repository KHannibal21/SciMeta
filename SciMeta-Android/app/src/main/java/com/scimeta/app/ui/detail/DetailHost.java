package com.scimeta.app.ui.detail;

/**
 * DetailFragment хостымен байланыс келісімі.
 * Телефонда — DetailActivity, планшетте — PublicationsFragment іске асырады.
 */
public interface DetailHost {

    /** Деталь жабылуы керек (жою / қолмен жабу). */
    void onDetailClosed();

    /** Жазба жоғалды (жойылған немесе БД-да жоқ). */
    void onDetailMissing();

    /** Толық экранға ашу (планшеттен). */
    void onOpenFullScreen(String publicationId);
}