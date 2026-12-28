package com.abangmie.miedash

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.wifi.WifiManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import java.net.HttpURLConnection
import java.net.URL

/** Berjaga di latar belakang: bila PC bertukar daripada mati kepada hidup, buka MieDash. */
class WatchService : Service() {

    companion object {
        private const val EVERY_MS = 10_000L
        private const val MISSES = 4          // 4 kali gagal berturut-turut baru dikira PC mati
        private const val CH = "jaga"
    }

    private val main = Handler(Looper.getMainLooper())
    private var worker: Thread? = null
    @Volatile private var target = ""
    private var wake: PowerManager.WakeLock? = null
    private var wifi: WifiManager.WifiLock? = null

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(i: Intent?, flags: Int, id: Int): Int {
        startForeground(1, note())
        if (!Auto.on(this)) { stopSelf(); return START_NOT_STICKY }
        hold()
        val ip = Auto.ip(this)
        if (worker?.isAlive != true || ip != target) {
            worker?.interrupt()
            target = ip
            val boot = i?.getBooleanExtra("boot", false) == true
            worker = Thread({ watch(ip, boot) }, "miedash-jaga").apply { isDaemon = true; start() }
        }
        return START_STICKY
    }

    private fun watch(ip: String, boot: Boolean) {
        // null = belum tahu. Selepas tablet dihidupkan, PC yang sudah hidup dikira "baru hidup".
        var online: Boolean? = if (boot) false else null
        var miss = 0
        try {
            while (target == ip) {
                if (sameNetwork()) {
                    if (alive(ip)) {
                        miss = 0
                        if (online == false && target == ip) main.post { open() }
                        online = true
                    } else if (++miss >= MISSES) online = false
                }   // tablet tiada WiFi: jangan buat kesimpulan tentang PC
                Thread.sleep(EVERY_MS)
            }
        } catch (_: InterruptedException) { }
    }

    private fun sameNetwork(): Boolean {
        val cm = getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
        val c = cm.getNetworkCapabilities(cm.activeNetwork ?: return false) ?: return false
        return c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
    }

    /** Pastikan yang menjawab memang agent MieDash, bukan peranti lain dengan IP yang sama */
    private fun alive(ip: String): Boolean {
        val base = ip.removePrefix("http://").trimEnd('/').let { if (it.contains(':')) it else "$it:5005" }
        for (path in arrayOf("ping", "stats")) {
            val r = runCatching {
                val h = URL("http://$base/$path").openConnection() as HttpURLConnection
                h.connectTimeout = 2500; h.readTimeout = 4000; h.useCaches = false
                try {
                    if (h.responseCode == 200) h.inputStream.bufferedReader().use { it.readText() } else ""
                } finally { h.disconnect() }
            }.getOrNull() ?: return false
            if (r.contains("\"miedash\"") || (r.contains("\"cpu\"") && r.contains("\"mem\""))) return true
        }
        return false
    }

    private fun open() {
        if (MainActivity.visible) return
        @Suppress("DEPRECATION")
        runCatching {
            (getSystemService(Context.POWER_SERVICE) as PowerManager).newWakeLock(
                PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP, "miedash:skrin").acquire(4000)
        }
        runCatching {
            startActivity(Intent(this, MainActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .putExtra("auto", true))
        }
    }

    /** Pastikan tablet tidak "tidur" sampai terlepas PC dihidupkan */
    private fun hold() {
        if (wake == null) runCatching {
            wake = (getSystemService(Context.POWER_SERVICE) as PowerManager)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "miedash:jaga").apply { setReferenceCounted(false); acquire() }
        }
        @Suppress("DEPRECATION")
        if (wifi == null) runCatching {
            wifi = (applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager)
                .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "miedash:jaga").apply { setReferenceCounted(false); acquire() }
        }
    }

    private fun note(): Notification {
        if (Build.VERSION.SDK_INT >= 26) {
            val ch = NotificationChannel(CH, "Buka sendiri bila PC hidup", NotificationManager.IMPORTANCE_MIN)
            ch.setShowBadge(false)
            (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).createNotificationChannel(ch)
        }
        val tap = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        return NotificationCompat.Builder(this, CH)
            .setSmallIcon(R.drawable.ic_jaga)
            .setContentTitle("MieDash menunggu ${Auto.name(this)}")
            .setContentText("Akan dibuka sendiri bila PC dihidupkan")
            .setPriority(NotificationCompat.PRIORITY_MIN).setOngoing(true).setContentIntent(tap).build()
    }

    override fun onDestroy() {
        target = ""
        worker?.interrupt()
        runCatching { wake?.release() }
        runCatching { wifi?.release() }
        super.onDestroy()
    }
}
