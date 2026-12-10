package com.scimeta.app.data.local.dao;

import androidx.room.Dao;
import androidx.room.Insert;
import androidx.room.Query;

import com.scimeta.app.data.local.entity.PendingOpEntity;

import java.util.List;

@Dao
public interface PendingOpDao {

    @Insert
    long insert(PendingOpEntity op);

    @Query("SELECT * FROM pending_ops ORDER BY createdAt ASC")
    List<PendingOpEntity> getAll();

    @Query("SELECT COUNT(*) FROM pending_ops")
    int count();

    @Query("DELETE FROM pending_ops WHERE id = :id")
    void remove(long id);

    @Query("UPDATE pending_ops SET attempts = attempts + 1, lastError = :error WHERE id = :id")
    void recordFailure(long id, String error);

    @Query("DELETE FROM pending_ops WHERE attempts >= :maxAttempts")
    void dropExhausted(int maxAttempts);

    @Query("DELETE FROM pending_ops")
    void clear();
}