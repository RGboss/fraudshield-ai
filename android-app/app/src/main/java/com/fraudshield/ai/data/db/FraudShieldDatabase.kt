package com.fraudshield.ai.data.db

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase

@Database(
    entities = [
        SanitizedNotificationEntity::class,
        TransactionEntity::class,
        ReconciliationGroupEntity::class,
    ],
    version = 4,
    exportSchema = false,
)
abstract class FraudShieldDatabase : RoomDatabase() {
    abstract fun sanitizedNotificationDao(): SanitizedNotificationDao
    abstract fun transactionDao(): TransactionDao
    abstract fun reconciliationGroupDao(): ReconciliationGroupDao

    companion object {
        private const val DATABASE_NAME = "fraudshield.db"

        @Volatile
        private var instance: FraudShieldDatabase? = null

        fun getInstance(context: Context): FraudShieldDatabase =
            instance ?: synchronized(this) {
                instance ?: Room.databaseBuilder(
                    context.applicationContext,
                    FraudShieldDatabase::class.java,
                    DATABASE_NAME,
                ).fallbackToDestructiveMigration().build().also { instance = it }
            }

        fun closeInstance() {
            synchronized(this) {
                instance?.close()
                instance = null
            }
        }
    }
}
