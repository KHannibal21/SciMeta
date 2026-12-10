package com.scimeta.app.data.local.db;

import android.content.Context;

import androidx.annotation.NonNull;
import androidx.room.Database;
import androidx.room.Room;
import androidx.room.RoomDatabase;
import androidx.room.TypeConverters;
import androidx.room.migration.Migration;
import androidx.sqlite.db.SupportSQLiteDatabase;

import com.scimeta.app.data.local.dao.FeedbackDao;
import com.scimeta.app.data.local.dao.PendingOpDao;
import com.scimeta.app.data.local.dao.PublicationDao;
import com.scimeta.app.data.local.dao.SearchHistoryDao;
import com.scimeta.app.data.local.entity.FeedbackEntity;
import com.scimeta.app.data.local.entity.PendingOpEntity;
import com.scimeta.app.data.local.entity.PublicationEntity;
import com.scimeta.app.data.local.entity.SearchHistoryEntity;

/** SciMeta локальды дерекқоры (v3). */
@Database(
        entities = {
                PublicationEntity.class,
                FeedbackEntity.class,
                SearchHistoryEntity.class,
                PendingOpEntity.class
        },
        version = 3,
        exportSchema = true
)
@TypeConverters(Converters.class)
public abstract class AppDatabase extends RoomDatabase {

    private static final String NAME = "scimeta.db";
    private static volatile AppDatabase instance;

    public abstract PublicationDao publicationDao();

    public abstract FeedbackDao feedbackDao();

    public abstract SearchHistoryDao searchHistoryDao();

    public abstract PendingOpDao pendingOpDao();

    /** v1 → v2: offline кезек кестесі. */
    static final Migration MIGRATION_1_2 = new Migration(1, 2) {
        @Override
        public void migrate(@NonNull SupportSQLiteDatabase db) {
            db.execSQL("CREATE TABLE IF NOT EXISTS `pending_ops` ("
                    + "`id` INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL, "
                    + "`kind` TEXT NOT NULL, "
                    + "`payload` TEXT, "
                    + "`createdAt` INTEGER NOT NULL, "
                    + "`attempts` INTEGER NOT NULL, "
                    + "`lastError` TEXT)");
            db.execSQL("CREATE INDEX IF NOT EXISTS `index_pending_ops_createdAt` "
                    + "ON `pending_ops` (`createdAt`)");
        }
    };

    /** v2 → v3: тұрақты құжат жолы мен өлшемі. */
    static final Migration MIGRATION_2_3 = new Migration(2, 3) {
        @Override
        public void migrate(@NonNull SupportSQLiteDatabase db) {
            db.execSQL("ALTER TABLE `publications` ADD COLUMN `filePath` TEXT");
            db.execSQL("ALTER TABLE `publications` ADD COLUMN "
                    + "`fileSizeBytes` INTEGER NOT NULL DEFAULT 0");
        }
    };

    public static AppDatabase get(Context context) {
        if (instance == null) {
            synchronized (AppDatabase.class) {
                if (instance == null) {
                    instance = Room.databaseBuilder(
                                    context.getApplicationContext(),
                                    AppDatabase.class,
                                    NAME)
                            .addMigrations(MIGRATION_1_2, MIGRATION_2_3)
                            .fallbackToDestructiveMigrationOnDowngrade()
                            .build();
                }
            }
        }
        return instance;
    }
}