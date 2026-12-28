package com.abangmie.miedash

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.PowerManager
import android.provider.Settings
import androidx.core.content.ContextCompat

/** Tetapan "Buka sendiri bila PC hidup" */
object Auto {
    private fun p(c: Context) = c.getSharedPreferences("auto", Context.MODE_PRIVATE)
    fun on(c: Context) = p(c).getBoolean("on", false) && ip(c).isNotEmpty()
    fun ip(c: Context): String = p(c).getString("ip", "") ?: ""
    fun name(c: Context): String = p(c).getString("name", "PC") ?: "PC"
    fun save(c: Context, on: Boolean, ip: String, name: String) =
        p(c).edit().putBoolean("on", on).putString("ip", ip.trim()).putString("name", name.trim()).apply()

    fun canOpen(c: Context) = Settings.canDrawOverlays(c)
    fun canStay(c: Context) =
        (c.getSystemService(Context.POWER_SERVICE) as PowerManager).isIgnoringBatteryOptimizations(c.packageName)

    /** Hidupkan atau matikan penjaga ikut tetapan. [boot] = tablet baru dihidupkan. */
    fun apply(c: Context, boot: Boolean = false) {
        val i = Intent(c, WatchService::class.java).putExtra("boot", boot)
        if (on(c)) runCatching { ContextCompat.startForegroundService(c, i) } else c.stopService(i)
    }
}

/** Sambung semula berjaga selepas tablet dihidupkan atau app dikemas kini */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(c: Context, i: Intent) {
        when (i.action) {
            Intent.ACTION_BOOT_COMPLETED -> Auto.apply(c, boot = true)
            Intent.ACTION_MY_PACKAGE_REPLACED -> Auto.apply(c)
        }
    }
}
