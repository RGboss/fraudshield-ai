package com.fraudshield.ai

import androidx.room.Room
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.fraudshield.ai.data.db.FraudShieldDatabase
import com.fraudshield.ai.data.db.TransactionEntity
import com.fraudshield.ai.security.KeystoreAesGcmEncryptionService
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class RoomInstrumentationTest {
    @Test
    fun encryptedPersistenceAndDeletionWorkOnDevice() { runBlocking {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val dbName = "test_fraudshield.db"
        ctx.deleteDatabase(dbName)

        val encryptionService = KeystoreAesGcmEncryptionService()
        encryptionService.deleteKey()

        val plaintextTransactionId = "synthetic-txn-ACCT-4242-1700000000000"
        val ciphertext = encryptionService.encrypt(plaintextTransactionId)
        assertNotEquals(plaintextTransactionId, ciphertext)
        assertFalse(ciphertext.contains(plaintextTransactionId))

        val transactionId = "txn_synthetic_1"
        var db = Room.databaseBuilder(ctx, FraudShieldDatabase::class.java, dbName).build()
        db.transactionDao().insert(
            TransactionEntity(
                id = transactionId,
                sourceRecordId = "src_synthetic_1",
                transactionId = ciphertext,
                reconciliationGroupId = "grp_synthetic_1",
                idempotencyKey = "idem_synthetic_1",
                amountPaise = 125_000L,
                status = "SUCCESS",
                lifecycle = "COMPLETED",
                anomalyStatus = "NONE",
            ),
        )
        db.close()

        db = Room.databaseBuilder(ctx, FraudShieldDatabase::class.java, dbName).build()
        val stored = db.transactionDao().getById(transactionId)
        assertNotNull(stored)
        assertEquals(ciphertext, stored!!.transactionId)
        assertFalse(stored.transactionId.contains(plaintextTransactionId))
        assertFalse(stored.transactionId.contains("ACCT-4242"))

        val decrypted = encryptionService.decrypt(stored.transactionId)
        assertEquals(plaintextTransactionId, decrypted)

        assertEquals(1, db.transactionDao().deleteById(transactionId))
        assertEquals(0, db.transactionDao().count())
        db.close()
        ctx.deleteDatabase(dbName)
    }
}
}
