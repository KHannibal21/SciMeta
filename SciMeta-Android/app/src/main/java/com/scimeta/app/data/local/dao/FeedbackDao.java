package com.scimeta.app.data.local.dao;

import androidx.room.Dao;
import androidx.room.Insert;
import androidx.room.OnConflictStrategy;
import androidx.room.Query;

import com.scimeta.app.data.local.entity.FeedbackEntity;

import java.util.List;

@Dao
public interface FeedbackDao {

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    long insert(FeedbackEntity entity);

    @Query("SELECT * FROM feedback ORDER BY createdAt DESC")
    List<FeedbackEntity> getAll();

    @Query("SELECT * FROM feedback WHERE synced = 0 ORDER BY createdAt ASC")
    List<FeedbackEntity> getUnsynced();

    @Query("UPDATE feedback SET synced = 1 WHERE id = :id")
    void markSynced(long id);

    @Query("SELECT COUNT(*) FROM feedback")
    int count();

    @Query("DELETE FROM feedback")
    void clear();
}