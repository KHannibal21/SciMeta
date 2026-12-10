package com.scimeta.app.data.local.dao;

import androidx.room.Dao;
import androidx.room.Insert;
import androidx.room.OnConflictStrategy;
import androidx.room.Query;
import androidx.room.Transaction;

import com.scimeta.app.data.local.entity.PublicationEntity;

import java.util.List;

@Dao
public interface PublicationDao {

    @Query("SELECT * FROM publications WHERE pendingDelete = 0 "
            + "ORDER BY orderIndex ASC, addedAt DESC")
    List<PublicationEntity> getAll();

    @Query("SELECT * FROM publications WHERE id = :id LIMIT 1")
    PublicationEntity getById(String id);

    @Query("SELECT * FROM publications WHERE serverId = :serverId LIMIT 1")
    PublicationEntity getByServerId(int serverId);

    @Query("SELECT * FROM publications WHERE pendingUpload = 1")
    List<PublicationEntity> getPendingUploads();

    @Query("SELECT COUNT(*) FROM publications WHERE pendingDelete = 0")
    int count();

    @Query("SELECT MIN(orderIndex) FROM publications")
    Integer minOrder();

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    void upsert(PublicationEntity entity);

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    void upsertAll(List<PublicationEntity> entities);

    @Query("UPDATE publications SET favorite = :favorite, updatedAt = :now WHERE id = :id")
    void setFavorite(String id, boolean favorite, long now);

    @Query("UPDATE publications SET orderIndex = :order WHERE id = :id")
    void setOrder(String id, int order);

    @Query("UPDATE publications SET pendingUpload = 0, serverId = :serverId, "
            + "updatedAt = :now WHERE id = :id")
    void markUploaded(String id, int serverId, long now);

    @Query("UPDATE publications SET lastViewedAt = :now, viewCount = viewCount + 1 "
            + "WHERE id = :id")
    void touchView(String id, long now);

    @Query("DELETE FROM publications WHERE id IN (:ids)")
    void deleteByIds(List<String> ids);

    @Query("DELETE FROM publications")
    void clear();

    @Query("SELECT category AS label, COUNT(*) AS total FROM publications "
            + "WHERE pendingDelete = 0 AND category IS NOT NULL GROUP BY category")
    List<LabelCount> countByCategory();

    @Query("SELECT CAST(year AS TEXT) AS label, COUNT(*) AS total FROM publications "
            + "WHERE pendingDelete = 0 AND year IS NOT NULL GROUP BY year ORDER BY year ASC")
    List<LabelCount> countByYear();

    @Transaction
    default void replaceAll(List<PublicationEntity> entities) {
        clear();
        upsertAll(entities);
    }

    /** Агрегация нәтижесі. */
    class LabelCount {
        public String label;
        public int total;
    }
}