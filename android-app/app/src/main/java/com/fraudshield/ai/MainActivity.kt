package com.fraudshield.ai

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.fraudshield.ai.ui.FraudShieldRoot
import com.fraudshield.ai.ui.theme.FraudShieldTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { FraudShieldTheme { FraudShieldRoot() } }
    }
}
