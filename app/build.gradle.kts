plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.android)
}

android {
    namespace = "com.abangmie.miedash"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.abangmie.miedash"
        minSdk = 24
        // 30: app peribadi (bukan Play Store); servis latar & buka sendiri perlukan peraturan ini
        targetSdk = 30
        // Tukar nombor dalam fail VERSION (dan VER dalam web/dashboard.html) bila update
        val ver = rootProject.file("VERSION").readText().trim()
        versionName = ver
        versionCode = ver.split(".").let { it[0].toInt() * 100 + it[1].toInt() }
    }
    buildTypes {
        release { isMinifyEnabled = false }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    lint { checkReleaseBuilds = false }
    buildFeatures { buildConfig = true }
}

// Satu sumber dashboard: salin web/dashboard.html ke assets setiap kali build
val copyDashboard by tasks.registering(Copy::class) {
    from(rootProject.file("web/dashboard.html"))
    into(layout.projectDirectory.dir("src/main/assets"))
}
tasks.named("preBuild") { dependsOn(copyDashboard) }

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.appcompat)
    implementation(libs.androidx.webkit)
}
