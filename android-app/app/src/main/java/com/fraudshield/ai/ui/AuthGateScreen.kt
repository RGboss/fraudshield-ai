package com.fraudshield.ai.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Login
import androidx.compose.material.icons.rounded.ErrorOutline
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Mail
import androidx.compose.material.icons.rounded.PersonAdd
import androidx.compose.material.icons.rounded.Shield
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.fraudshield.ai.data.AuthRepository
import com.fraudshield.ai.ui.theme.CardSurface
import com.fraudshield.ai.ui.theme.Coral
import com.fraudshield.ai.ui.theme.CyberCyan
import com.fraudshield.ai.ui.theme.ElectricIndigo
import com.fraudshield.ai.ui.theme.Obsidian
import com.fraudshield.ai.ui.theme.OutlineDark
import com.fraudshield.ai.ui.theme.TextMuted
import com.fraudshield.ai.ui.theme.TextPrimary
import com.fraudshield.ai.ui.theme.TextSecondary
import kotlinx.coroutines.launch

@Composable
fun AuthGateScreen(
    authRepository: AuthRepository,
    onAuthenticated: () -> Unit,
) {
    val scope = rememberCoroutineScope()
    var createAccount by rememberSaveable { mutableStateOf(false) }
    var email by rememberSaveable { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var showPassword by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var errorMessage by remember { mutableStateOf<String?>(null) }

    fun submit() {
        if (busy) return
        val trimmedEmail = email.trim()
        val validationError = when {
            trimmedEmail.isBlank() -> "Enter your email address."
            !trimmedEmail.contains("@") -> "Enter a valid email address."
            password.isBlank() -> "Enter your password."
            createAccount && password.length < 8 -> "Password must be at least 8 characters."
            else -> null
        }
        if (validationError != null) {
            errorMessage = validationError
            return
        }
        errorMessage = null
        busy = true
        scope.launch {
            try {
                if (createAccount) {
                    authRepository.createAccount(trimmedEmail, password).getOrThrow()
                } else {
                    authRepository.signIn(trimmedEmail, password).getOrThrow()
                }
                password = ""
                onAuthenticated()
            } catch (error: Exception) {
                errorMessage = error.message ?: "Authentication failed"
            } finally {
                busy = false
            }
        }
    }

    val accent = if (createAccount) ElectricIndigo else CyberCyan

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    listOf(
                        Color(0xFF0C0C14),
                        Obsidian,
                        Color(0xFF08080C),
                    )
                )
            )
            .imePadding(),
    ) {
        Box(
            modifier = Modifier
                .align(Alignment.TopCenter)
                .fillMaxWidth()
                .height(360.dp)
                .background(
                    Brush.radialGradient(
                        colors = listOf(
                            ElectricIndigo.copy(alpha = 0.26f),
                            ElectricIndigo.copy(alpha = 0.08f),
                            Color.Transparent,
                        ),
                        radius = 720f,
                    )
                ),
        )
        Box(
            modifier = Modifier
                .align(Alignment.BottomEnd)
                .size(260.dp)
                .background(
                    Brush.radialGradient(
                        colors = listOf(
                            CyberCyan.copy(alpha = 0.12f),
                            Color.Transparent,
                        ),
                        radius = 520f,
                    )
                ),
        )

        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 22.dp)
                .padding(top = 44.dp, bottom = 28.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Box(
                modifier = Modifier.size(92.dp),
                contentAlignment = Alignment.Center,
            ) {
                ShieldPulseIndicator(
                    accent = CyberCyan,
                    size = 92.dp,
                )
            }
            Spacer(modifier = Modifier.height(12.dp))
            Text(
                text = "FraudShield AI",
                style = MaterialTheme.typography.headlineMedium,
                fontSize = 28.sp,
                color = TextPrimary,
                fontWeight = FontWeight.Bold,
                textAlign = TextAlign.Center,
            )
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "Intelligent fraud protection for every payment",
                style = MaterialTheme.typography.bodyMedium,
                color = TextSecondary,
                textAlign = TextAlign.Center,
            )
            Spacer(modifier = Modifier.height(10.dp))
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
                modifier = Modifier
                    .clip(RoundedCornerShape(50))
                    .background(ElectricIndigo.copy(alpha = 0.12f))
                    .border(
                        width = 1.dp,
                        color = ElectricIndigo.copy(alpha = 0.3f),
                        shape = RoundedCornerShape(50),
                    )
                    .padding(horizontal = 12.dp, vertical = 6.dp),
            ) {
                Icon(
                    imageVector = Icons.Rounded.Shield,
                    contentDescription = null,
                    tint = CyberCyan,
                    modifier = Modifier.size(14.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "BANK-GRADE PROTECTION",
                    style = MaterialTheme.typography.labelSmall,
                    color = TextSecondary,
                    fontWeight = FontWeight.Bold,
                    letterSpacing = 1.1.sp,
                )
            }
            Spacer(modifier = Modifier.height(24.dp))

            GlowCard(
                modifier = Modifier.fillMaxWidth(),
                accent = accent,
                contentPadding = PaddingValues(18.dp),
            ) {
                Text(
                    text = if (createAccount) "Create your account" else "Welcome back",
                    style = MaterialTheme.typography.titleLarge,
                    color = TextPrimary,
                )
                Spacer(modifier = Modifier.height(4.dp))
                Text(
                    text = if (createAccount) {
                        "Start monitoring your payments in seconds."
                    } else {
                        "Sign in to continue to your fraud dashboard."
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = TextSecondary,
                )
                Spacer(modifier = Modifier.height(16.dp))

                AuthModeToggle(
                    createAccount = createAccount,
                    enabled = !busy,
                    onModeChange = { create ->
                        createAccount = create
                        errorMessage = null
                    },
                )
                Spacer(modifier = Modifier.height(16.dp))

                OutlinedTextField(
                    value = email,
                    onValueChange = {
                        email = it
                        errorMessage = null
                    },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Email") },
                    leadingIcon = {
                        Icon(
                            imageVector = Icons.Rounded.Mail,
                            contentDescription = null,
                        )
                    },
                    singleLine = true,
                    enabled = !busy,
                    shape = RoundedCornerShape(16.dp),
                    textStyle = MaterialTheme.typography.bodyMedium,
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Email,
                        imeAction = ImeAction.Next,
                    ),
                    colors = authTextFieldColors(),
                )
                Spacer(modifier = Modifier.height(10.dp))

                OutlinedTextField(
                    value = password,
                    onValueChange = {
                        password = it
                        errorMessage = null
                    },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Password") },
                    leadingIcon = {
                        Icon(
                            imageVector = Icons.Rounded.Lock,
                            contentDescription = null,
                        )
                    },
                    trailingIcon = {
                        IconButton(onClick = { showPassword = !showPassword }) {
                            Icon(
                                imageVector = if (showPassword) {
                                    Icons.Rounded.VisibilityOff
                                } else {
                                    Icons.Rounded.Visibility
                                },
                                contentDescription = if (showPassword) {
                                    "Hide password"
                                } else {
                                    "Show password"
                                },
                            )
                        }
                    },
                    singleLine = true,
                    enabled = !busy,
                    shape = RoundedCornerShape(16.dp),
                    textStyle = MaterialTheme.typography.bodyMedium,
                    keyboardOptions = KeyboardOptions(
                        keyboardType = KeyboardType.Password,
                        imeAction = ImeAction.Done,
                    ),
                    visualTransformation = if (showPassword) {
                        VisualTransformation.None
                    } else {
                        PasswordVisualTransformation()
                    },
                    colors = authTextFieldColors(),
                )

                val currentError = errorMessage
                if (currentError != null) {
                    Spacer(modifier = Modifier.height(12.dp))
                    AuthErrorBanner(
                        title = if (createAccount) {
                            "Couldn't create account"
                        } else {
                            "Couldn't sign in"
                        },
                        message = currentError,
                    )
                }
                Spacer(modifier = Modifier.height(16.dp))

                PrimaryButton(
                    text = when {
                        busy && createAccount -> "Creating account…"
                        busy -> "Signing in…"
                        createAccount -> "Create Account"
                        else -> "Sign In"
                    },
                    icon = if (createAccount) {
                        Icons.Rounded.PersonAdd
                    } else {
                        Icons.AutoMirrored.Rounded.Login
                    },
                    accent = accent,
                    enabled = !busy,
                    loading = busy,
                    onClick = { submit() },
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            Spacer(modifier = Modifier.height(16.dp))
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center,
                modifier = Modifier.fillMaxWidth(),
            ) {
                Icon(
                    imageVector = Icons.Rounded.Lock,
                    contentDescription = null,
                    tint = TextMuted,
                    modifier = Modifier.size(13.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = "Encrypted end to end · Disposable emails are blocked",
                    style = MaterialTheme.typography.bodySmall,
                    color = TextMuted,
                    textAlign = TextAlign.Center,
                )
            }
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "An account is required to use FraudShield. " +
                    "Passwords must be at least 8 characters; " +
                    "invalid and disposable or temporary email domains are rejected.",
                style = MaterialTheme.typography.bodySmall,
                color = TextMuted.copy(alpha = 0.85f),
                textAlign = TextAlign.Center,
                lineHeight = 16.sp,
            )
        }
    }
}

@Composable
private fun AuthErrorBanner(
    title: String,
    message: String,
) {
    val shape = RoundedCornerShape(14.dp)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(Coral.copy(alpha = 0.12f))
            .border(1.dp, Coral.copy(alpha = 0.45f), shape)
            .padding(horizontal = 12.dp, vertical = 10.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Icon(
            imageVector = Icons.Rounded.ErrorOutline,
            contentDescription = null,
            tint = Coral,
            modifier = Modifier
                .padding(top = 1.dp)
                .size(18.dp),
        )
        Spacer(modifier = Modifier.width(9.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                style = MaterialTheme.typography.labelMedium,
                color = Coral,
                fontWeight = FontWeight.Bold,
            )
            Spacer(modifier = Modifier.height(2.dp))
            Text(
                text = message,
                style = MaterialTheme.typography.bodySmall,
                color = Color(0xFFFECDD3),
                lineHeight = 17.sp,
            )
        }
    }
}

@Composable
private fun AuthModeToggle(
    createAccount: Boolean,
    enabled: Boolean,
    onModeChange: (Boolean) -> Unit,
) {
    val shape = RoundedCornerShape(14.dp)
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(shape)
            .background(Color(0xFF121216))
            .border(1.dp, Color.White.copy(alpha = 0.06f), shape)
            .padding(4.dp),
        horizontalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        AuthModeSegment(
            label = "Sign In",
            selected = !createAccount,
            enabled = enabled,
            selectedColor = CyberCyan,
            modifier = Modifier.weight(1f),
            onClick = { onModeChange(false) },
        )
        AuthModeSegment(
            label = "Create Account",
            selected = createAccount,
            enabled = enabled,
            selectedColor = ElectricIndigo,
            modifier = Modifier.weight(1f),
            onClick = { onModeChange(true) },
        )
    }
}

@Composable
private fun AuthModeSegment(
    label: String,
    selected: Boolean,
    enabled: Boolean,
    selectedColor: Color,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(11.dp)
    Box(
        modifier = modifier
            .height(42.dp)
            .clip(shape)
            .background(
                if (selected) {
                    Brush.horizontalGradient(
                        listOf(
                            selectedColor,
                            selectedColor.copy(alpha = 0.82f),
                        )
                    )
                } else {
                    Brush.horizontalGradient(
                        listOf(Color.Transparent, Color.Transparent)
                    )
                }
            )
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text = label,
            style = MaterialTheme.typography.labelLarge,
            color = if (selected) Color.White else TextSecondary,
            fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
            maxLines = 1,
        )
    }
}

@Composable
private fun authTextFieldColors() = OutlinedTextFieldDefaults.colors(
    focusedTextColor = TextPrimary,
    unfocusedTextColor = TextPrimary,
    disabledTextColor = TextMuted,
    cursorColor = CyberCyan,
    focusedContainerColor = CardSurface,
    unfocusedContainerColor = CardSurface,
    disabledContainerColor = CardSurface,
    focusedBorderColor = CyberCyan,
    unfocusedBorderColor = OutlineDark,
    disabledBorderColor = OutlineDark,
    focusedLabelColor = CyberCyan,
    unfocusedLabelColor = TextMuted,
    disabledLabelColor = TextMuted,
    focusedLeadingIconColor = TextMuted,
    unfocusedLeadingIconColor = TextMuted,
    disabledLeadingIconColor = TextMuted,
    focusedTrailingIconColor = TextMuted,
    unfocusedTrailingIconColor = TextMuted,
    disabledTrailingIconColor = TextMuted,
)
