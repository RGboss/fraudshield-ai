package com.fraudshield.ai.data.db

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.OnConflictStrategy
import androidx.room.Query
import kotlinx.coroutines.flow.Flow

@Dao
interface SanitizedNotificationDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(entity: SanitizedNotificationEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertAll(entities: List<SanitizedNotificationEntity>)

    @Query("SELECT * FROM sanitized_notifications ORDER BY receivedAt DESC")
    suspend fun getAll(): List<SanitizedNotificationEntity>

    @Query("SELECT * FROM sanitized_notifications ORDER BY receivedAt DESC")
    fun observeAll(): Flow<List<SanitizedNotificationEntity>>

    @Query("SELECT * FROM sanitized_notifications WHERE id = :id")
    suspend fun getById(id: String): SanitizedNotificationEntity?

    @Query("SELECT COUNT(*) FROM sanitized_notifications")
    suspend fun count(): Int

    @Query("DELETE FROM sanitized_notifications WHERE id = :id")
    suspend fun deleteById(id: String): Int

    @Query("DELETE FROM sanitized_notifications WHERE receivedAt < :cutoff")
    suspend fun deleteOlderThan(cutoff: Long): Int

    @Query("DELETE FROM sanitized_notifications")
    suspend fun deleteAll(): Int
}

@Dao
interface TransactionDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(entity: TransactionEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertAll(entities: List<TransactionEntity>)

    @Query("SELECT * FROM transactions ORDER BY transactionId ASC")
    suspend fun getAll(): List<TransactionEntity>

    @Query("SELECT * FROM transactions WHERE syncStatus = 'PENDING' OR syncStatus = 'FAILED' ORDER BY transactionId ASC")
    suspend fun getPendingSync(): List<TransactionEntity>

    @Query("UPDATE transactions SET syncStatus = :syncStatus WHERE id IN (:ids)")
    suspend fun updateSyncStatus(ids: List<String>, syncStatus: String)

    @Query("UPDATE transactions SET syncStatus = :syncStatus WHERE id = :id")
    suspend fun updateSyncStatus(id: String, syncStatus: String)

    @Query("DELETE FROM transactions WHERE syncStatus = 'SYNCED'")
    suspend fun deleteSynced(): Int

    @Query("SELECT * FROM transactions ORDER BY rowid DESC")
    fun observeAll(): Flow<List<TransactionEntity>>

    @Query("UPDATE transactions SET anomalyStatus = :anomalyStatus WHERE id = :id")
    suspend fun updateAnomalyStatus(id: String, anomalyStatus: String)

    @Query("SELECT * FROM transactions WHERE id = :id")
    suspend fun getById(id: String): TransactionEntity?

    @Query("SELECT * FROM transactions WHERE lifecycle = :lifecycle")
    suspend fun getByLifecycle(lifecycle: String): List<TransactionEntity>

    @Query("SELECT * FROM transactions WHERE status = :status")
    suspend fun getByStatus(status: String): List<TransactionEntity>

    @Query("SELECT COUNT(*) FROM transactions")
    suspend fun count(): Int

    @Query("DELETE FROM transactions WHERE id = :id")
    suspend fun deleteById(id: String): Int

    @Query("DELETE FROM transactions WHERE lifecycle = :lifecycle")
    suspend fun deleteByLifecycle(lifecycle: String): Int

    @Query("DELETE FROM transactions")
    suspend fun deleteAll(): Int
}

@Dao
interface ReconciliationGroupDao {
    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insert(entity: ReconciliationGroupEntity)

    @Insert(onConflict = OnConflictStrategy.REPLACE)
    suspend fun insertAll(entities: List<ReconciliationGroupEntity>)

    @Query("SELECT * FROM reconciliation_groups ORDER BY id ASC")
    suspend fun getAll(): List<ReconciliationGroupEntity>

    @Query("SELECT * FROM reconciliation_groups WHERE id = :id")
    suspend fun getById(id: String): ReconciliationGroupEntity?

    @Query("SELECT COUNT(*) FROM reconciliation_groups")
    suspend fun count(): Int

    @Query("DELETE FROM reconciliation_groups WHERE id = :id")
    suspend fun deleteById(id: String): Int

    @Query("DELETE FROM reconciliation_groups")
    suspend fun deleteAll(): Int
}
