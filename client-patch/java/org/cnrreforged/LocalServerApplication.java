package org.cnrreforged;

import android.app.Application;

// Use the route that reads the local Photon endpoint from startCheck.
public final class LocalServerApplication extends Application {
    @Override public void onCreate() {
        super.onCreate();
        android.content.SharedPreferences prefs =
            getSharedPreferences(getPackageName() + ".v2.playerprefs", MODE_PRIVATE);
        int saved = prefs.getInt("CurServerTagSaved", -1);
        if (saved < 0 || saved > 5) {
            prefs.edit().putInt("CurServerTagSaved", 5).apply();
        }
    }
}
