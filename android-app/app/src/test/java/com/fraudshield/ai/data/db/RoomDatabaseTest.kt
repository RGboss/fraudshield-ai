package com.fraudshield.ai.data.db

import android.content.Context
import androidx.room.Room
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.ConscryptMode
import org.robolectric.annotation.SQLiteMode

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
@ConscryptMode(ConscryptMode.Mode.OFF)
@SQLiteMode(SQLiteMode.Mode.LEGACY)
class RoomDatabaseTest {
    private lateinit var db: FraudShieldDatabase

    @Before
    fun setUp() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        db = Room.inMemoryDatabaseBuilder(context, FraudShieldDatabase::class.java)
            .allowMainThreadQueries()
            .build()
    }

    @After
    fun tearDown() {
        db.close()
    }

    private fun notification(id: String, receivedAt: Long = 100L) =
        SanitizedNotificationEntity(
            id = id,
            sourcePackage = "com.example.bank",
            redactedText = "Payment [REDACTED]",
            receivedAt = receivedAt,
        )

    private fun transaction(id: String, lifecycle: String = "COMPLETED", status: String = "SUCCESS") =
        TransactionEntity(
            id = id,
            sourceRecordId = "src_$id",
            transactionId = "txn_$id",
            reconciliationGroupId = "grp_$id",
            idempotencyKey = "idem_$id",
            amountPaise = 10_000L,
            status = status,
            lifecycle = lifecycle,
            anomalyStatus = "NONE",
        )

    @Test
    fun insertAndReadNotification() = runBlocking {
        db.sanitizedNotificationDao().insert(notification("n1"))
        val loaded = db.sanitizedNotificationDao().getById("n1")
        assertNotNull(loaded)
        assertEquals("com.example.bank", loaded!!.sourcePackage)
        assertEquals("Payment [REDACTED]", loaded.redactedText)
    }

    @Test
    fun replaceNotificationWithSameId() = runBlocking {
        db.sanitizedNotificationDao().insert(notification("n1", 100L))
        db.sanitizedNotificationDao().insert(notification("n1", 200L).copy(redactedText = "updated"))
        val loaded = db.sanitizedNotificationDao().getById("n1")
        assertEquals("updated", loaded!!.redactedText)
        assertEquals(200L, loaded.receivedAt)
        assertEquals(1, db.sanitizedNotificationDao().count())
    }

    @Test
    fun notificationsOrderedNewestFirst() = runBlocking {
        db.sanitizedNotificationDao().insert(notification("old", 100L))
        db.sanitizedNotificationDao().insert(notification("new", 300L))
        db.sanitizedNotificationDao().insert(notification("mid", 200L))
        val all = db.sanitizedNotificationDao().getAll()
        assertEquals(listOf("new", "mid", "old"), all.map { it.id })
    }

    @Test
    fun insertAllNotifications() = runBlocking {
        db.sanitizedNotificationDao().insertAll(listOf(notification("a"), notification("b")))
        assertEquals(2, db.sanitizedNotificationDao().count())
    }

    @Test
    fun deleteNotificationById() = runBlocking {
        db.sanitizedNotificationDao().insert(notification("a"))
        db.sanitizedNotificationDao().insert(notification("b"))
        assertEquals(1, db.sanitizedNotificationDao().deleteById("a"))
        assertEquals(0, db.sanitizedNotificationDao().deleteById("missing"))
        assertNull(db.sanitizedNotificationDao().getById("a"))
        assertEquals(1, db.sanitizedNotificationDao().count())
    }

    @Test
    fun deleteNotificationsOlderThanCutoff() = runBlocking {
        db.sanitizedNotificationDao().insertAll(
            listOf(
                notification("old1", 100L),
                notification("old2", 199L),
                notification("keep", 200L),
                notification("new", 300L),
            ),
        )
        val deleted = db.sanitizedNotificationDao().deleteOlderThan(200L)
        assertEquals(2, deleted)
        assertEquals(listOf("new", "keep"), db.sanitizedNotificationDao().getAll().map { it.id })
    }

    @Test
    fun deleteAllNotifications() = runBlocking {
        db.sanitizedNotificationDao().insertAll(listOf(notification("a"), notification("b")))
        assertEquals(2, db.sanitizedNotificationDao().deleteAll())
        assertEquals(0, db.sanitizedNotificationDao().count())
    }

    @Test
    fun insertAndReadTransaction() = runBlocking {
        db.transactionDao().insert(transaction("t1"))
        val loaded = db.transactionDao().getById("txn_t1")
        assertNotNull(loaded)
        assertEquals(10_000L, loaded!!.amountPaise)
        assertEquals("NONE", loaded.anomalyStatus)
    }

    @Test
    fun queryTransactionsByLifecycle() = runBlocking {
        db.transactionDao().insertAll(
            listOf(
                transaction("t1", lifecycle = "COMPLETED"),
                transaction("t2", lifecycle = "FAILED"),
                transaction("t3", lifecycle = "PENDING"),
                transaction("t4", lifecycle = "COMPLETED"),
            ),
        )
        val completed = db.transactionDao().getByLifecycle("COMPLETED")
        assertEquals(listOf("txn_t1", "txn_t4"), completed.map { it.id })
        assertEquals(1, db.transactionDao().getByLifecycle("FAILED").size)
    }

    @Test
    fun queryTransactionsByStatus() = runBlocking {
        db.transactionDao().insertAll(
            listOf(
                transaction("t1", status = "SUCCESS"),
                transaction("t2", status = "FAILED"),
            ),
        )
        assertEquals(listOf("txn_t2"), db.transactionDao().getByStatus("FAILED").map { it.id })
    }

    @Test
    fun deleteTransactionById() = runBlocking {
        db.transactionDao().insert(transaction("t1"))
        assertEquals(1, db.transactionDao().deleteById("txn_t1"))
        assertEquals(0, db.transactionDao().deleteById("txn_t1"))
        assertEquals(0, db.transactionDao().count())
    }

    @Test
    fun deleteTransactionsByLifecycle() = runBlocking {
        db.transactionDao().insertAll(
            listOf(
                transaction("t1", lifecycle = "FAILED"),
                transaction("t2", lifecycle = "FAILED"),
                transaction("t3", lifecycle = "COMPLETED"),
            ),
        )
        assertEquals(2, db.transactionDao().deleteByLifecycle("FAILED"))
        assertEquals(1, db.transactionDao().count())
        assertEquals("txn_t3", db.transactionDao().getAll().single().id)
    }

    @Test
    fun deleteAllTransactions() = runBlocking {
        db.transactionDao().insertAll(listOf(transaction("t1"), transaction("t2")))
        assertEquals(2, db.transactionDao().deleteAll())
        assertEquals(0, db.transactionDao().count())
    }

    @Test
    fun reconciliationGroupRoundTrip() = runBlocking {
        val group = ReconciliationGroupEntity("grp1", transactionCount = 3, totalPaise = 300_000L)
        db.reconciliationGroupDao().insert(group)
        val loaded = db.reconciliationGroupDao().getById("grp1")
        assertNotNull(loaded)
        assertEquals(3, loaded!!.transactionCount)
        assertEquals(300_000L, loaded.totalPaise)
    }

    @Test
    fun deleteReconciliationGroupByIdAndAll() = runBlocking {
        db.reconciliationGroupDao().insertAll(
            listOf(
                ReconciliationGroupEntity("g1", 1, 100L),
                ReconciliationGroupEntity("g2", 2, 200L),
            ),
        )
        assertEquals(1, db.reconciliationGroupDao().deleteById("g1"))
        assertEquals(1, db.reconciliationGroupDao().count())
        assertEquals(1, db.reconciliationGroupDao().deleteAll())
        assertEquals(0, db.reconciliationGroupDao().count())
    }
}
