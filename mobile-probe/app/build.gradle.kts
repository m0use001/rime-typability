plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "com.uniability.typrobe"
    compileSdk = 35
    defaultConfig {
        applicationId = "com.uniability.typrobe"
        minSdk = 31
        targetSdk = 35
        versionCode = 1
        versionName = "0.1"
    }
    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    packaging {
        // 模型三件套约 43MB，probe 不压体积
        resources.excludes += setOf()
    }
}

dependencies {
    // 1.22+ 起官方 .so 做 16KB 页对齐（Android 15+ 硬要求）；
    // 1.20.0 未对齐会在 Android 15+ 弹兼容性警告
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.32.0")
}
