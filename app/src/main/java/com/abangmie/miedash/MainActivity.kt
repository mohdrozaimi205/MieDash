package com.abangmie.miedash

import android.annotation.SuppressLint
import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.provider.Settings
import android.view.WindowManager
import android.webkit.JavascriptInterface
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebSettings
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.Toast
import androidx.activity.OnBackPressedCallback
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import org.json.JSONObject

class MainActivity : AppCompatActivity() {

    private lateinit var web: WebView
    private var usingLocal = false
    private var dlId = -1L

    companion object {
        // Dashboard terbaru dari GitHub Pages — setiap update terus masuk app
        /** Sedang di skrin sekarang? */
        @Volatile var visible = false

        const val ONLINE = "https://mohdrozaimi205.github.io/MieDash/"
        const val OFFLINE = "file:///android_asset/dashboard.html"
    }

    /** Jambatan untuk dashboard: versi app & muat turun + pasang APK baru */
    inner class Bridge {
        @JavascriptInterface fun versionCode(): Int = BuildConfig.VERSION_CODE
        @JavascriptInterface fun versionName(): String = BuildConfig.VERSION_NAME
        /** Tetapan "Buka sendiri bila PC hidup" + izin yang masih kurang */
        @JavascriptInterface fun autoGet(): String = JSONObject()
            .put("on", Auto.on(this@MainActivity)).put("ip", Auto.ip(this@MainActivity))
            .put("open", Auto.canOpen(this@MainActivity)).put("stay", Auto.canStay(this@MainActivity)).toString()
        @JavascriptInterface fun autoSet(on: Boolean, ip: String, name: String) {
            Auto.save(this@MainActivity, on, ip, name)
            runOnUiThread { Auto.apply(this@MainActivity) }
        }
        @JavascriptInterface fun autoPermit() { runOnUiThread { permit() } }
        @JavascriptInterface fun update(url: String) { runOnUiThread { download(url) } }
    }

    /** Buka skrin izin seterusnya yang belum diberi */
    @SuppressLint("BatteryLife")
    private fun permit() {
        val pkg = Uri.parse("package:$packageName")
        val steps = when {
            !Auto.canOpen(this) -> listOf(Settings.ACTION_MANAGE_OVERLAY_PERMISSION to pkg, Settings.ACTION_MANAGE_OVERLAY_PERMISSION to null)
            !Auto.canStay(this) -> listOf(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS to pkg, Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS to null)
            else -> return
        }
        steps.any { (a, d) -> runCatching { startActivity(Intent(a, d)) }.isSuccess }
    }

    /** Dibuka oleh WatchService: hidupkan skrin dan papar walaupun tablet berkunci */
    private fun wakeIfAuto(i: Intent?) {
        val auto = i?.getBooleanExtra("auto", false) == true
        if (Build.VERSION.SDK_INT >= 27) { setShowWhenLocked(auto); setTurnScreenOn(auto) }
        else {
            @Suppress("DEPRECATION")
            val f = WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            if (auto) window.addFlags(f) else window.clearFlags(f)
        }
    }

    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); setIntent(intent); wakeIfAuto(intent) }

    private val done = object : BroadcastReceiver() {
        override fun onReceive(c: Context, i: Intent) {
            val id = i.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1)
            if (id != dlId) return
            val dm = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
            val apk = dm.getUriForDownloadedFile(id)
            if (apk == null) { Toast.makeText(c, "Muat turun gagal. Cuba lagi.", Toast.LENGTH_LONG).show(); return }
            val install = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(apk, "application/vnd.android.package-archive")
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            runCatching { startActivity(install) }.onFailure {
                Toast.makeText(c, "Buka fail MieDash.apk untuk pasang.", Toast.LENGTH_LONG).show()
            }
        }
    }

    private fun download(url: String) {
        runCatching {
            val dm = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
            val r = DownloadManager.Request(Uri.parse(url))
                .setTitle("Kemas kini MieDash")
                .setMimeType("application/vnd.android.package-archive")
                .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
                .setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, "MieDash-${System.currentTimeMillis()}.apk")
            dlId = dm.enqueue(r)
            Toast.makeText(this, "Memuat turun kemas kini…", Toast.LENGTH_SHORT).show()
        }.onFailure { startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url))) }
    }

    @SuppressLint("SetJavaScriptEnabled", "JavascriptInterface")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        wakeIfAuto(intent)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        ContextCompat.registerReceiver(this, done, IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE), ContextCompat.RECEIVER_EXPORTED)

        web = WebView(this).apply {
            setBackgroundColor(0xFF05080E.toInt())
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = true
            @Suppress("DEPRECATION")
            settings.allowUniversalAccessFromFileURLs = true
            settings.mediaPlaybackRequiresUserGesture = false
            settings.textZoom = 100
            settings.cacheMode = WebSettings.LOAD_NO_CACHE
            settings.mixedContentMode = WebSettings.MIXED_CONTENT_ALWAYS_ALLOW
            settings.userAgentString = settings.userAgentString + " MieDashApp/" + BuildConfig.VERSION_NAME
            addJavascriptInterface(Bridge(), "MieApp")
            webViewClient = object : WebViewClient() {
                override fun onReceivedError(view: WebView, req: WebResourceRequest, err: WebResourceError) {
                    if (req.isForMainFrame && !usingLocal) { usingLocal = true; view.loadUrl(OFFLINE) }
                }
            }
            webChromeClient = WebChromeClient()
        }
        setContentView(web)
        hideBars()
        web.loadUrl(ONLINE)
        Auto.apply(this)

        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                web.evaluateJavascript(
                    "(function(){var o=0;['modal','askM','pcM','updM'].forEach(function(i){var m=document.getElementById(i);if(m&&m.classList.contains('on')){m.classList.remove('on');o=1}});return o})()"
                ) { r -> if (r != "1") finish() }
            }
        })
    }

    private fun hideBars() {
        WindowCompat.setDecorFitsSystemWindows(window, false)
        WindowInsetsControllerCompat(window, window.decorView).apply {
            hide(WindowInsetsCompat.Type.systemBars())
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
        }
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) hideBars()
    }

    override fun onResume() { super.onResume(); web.onResume(); visible = true }
    override fun onPause() { visible = false; web.onPause(); super.onPause() }
    override fun onDestroy() { runCatching { unregisterReceiver(done) }; super.onDestroy() }
}
