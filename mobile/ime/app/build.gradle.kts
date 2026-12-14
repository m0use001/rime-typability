plugins {
    // AGP 9 内置 Kotlin 支持；再应用 org.jetbrains.kotlin.android 会撞名
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

android {
    namespace = "com.uniability.typability"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.uniability.typability"
        minSdk = 26
        targetSdk = 37
        versionCode = 1
        versionName = "0.1.0"
        // 与 fork 趟通的参数一致：静态 STL，rime-static 里有 C++ 异常/RTTI
        externalNativeBuild {
            cmake {
                arguments("-DANDROID_STL=c++_static")
                // arm64-v8a = 真机；x86_64 = 模拟器（用于与 Gboard 同机对比验收）
                abiFilters += listOf("arm64-v8a", "x86_64")
            }
        }
    }

    externalNativeBuild {
        cmake {
            version = "4.1.2"
            path = file("src/main/jni/CMakeLists.txt")
        }
    }

    buildTypes {
        debug {
            applicationIdSuffix = ".debug"
        }
        release {
            isMinifyEnabled = false
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
    }
}

dependencies {
    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.appcompat:appcompat:1.7.1")
    // ComposeView 挂进 InputMethodService 需要 LifecycleOwner / SavedStateRegistryOwner
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.9.1")
    implementation("androidx.savedstate:savedstate-ktx:1.3.1")

    // Compose + Material 3 Expressive（1.4.0-alpha 含 expressive API：
    // MotionScheme / expressive shapes / typography）
    implementation(platform("androidx.compose:compose-bom:2025.06.01"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3:1.4.0-alpha13")
    // Material Icons：按键用官方图标（Shift/退格/回车/语言切换），不用 Unicode 符号
    implementation("androidx.compose.material:material-icons-extended")
    implementation("androidx.activity:activity-compose:1.10.1")
}
