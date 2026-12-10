package com.scimeta.app.data.local.dao;

import androidx.room.Dao;
import androidx.room.Insert;
import androidx.room.OnConflictStrategy;
import androidx.room.Query;

import com.scimeta.app.data.local.entity.SearchHistoryEntity;

import java.util.List;

@Dao
public interface SearchHistoryDao {

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    void put(SearchHistoryEntity entity);

    @Query("SELECT query FROM search_history ORDER BY usedAt DESC LIMIT :limit")
    List<String> recent(int limit);

    @Query("DELETE FROM search_history WHERE query = :query")
    void remove(String query);

    @Query("DELETE FROM search_history")
    void clear();
}