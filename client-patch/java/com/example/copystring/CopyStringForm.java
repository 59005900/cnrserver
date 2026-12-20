package com.example.copystring;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import com.unity3d.player.UnityPlayer;
import org.cnrreforged.StubLog;

public class CopyStringForm {
    private static CopyStringForm instance;
    private final String gameObjectName;

    private CopyStringForm(String gameObjectName) {
        this.gameObjectName = gameObjectName;
    }

    public static CopyStringForm GetInstance(String gameObjectName) {
        StubLog.call("CopyStringForm.GetInstance", gameObjectName);
        if (instance == null) instance = new CopyStringForm(gameObjectName);
        return instance;
    }

    public static CopyStringForm GetInstance() {
        return GetInstance("");
    }

    public void onClickCopy(final String text) {
        StubLog.call("CopyStringForm.onClickCopy", text);
        final Activity activity = UnityPlayer.currentActivity;
        if (activity == null) return;
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
                if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("text", text));
            }
        });
    }

    public String getClipboardText() {
        Activity activity = UnityPlayer.currentActivity;
        if (activity == null) return "";
        ClipboardManager cm = (ClipboardManager) activity.getSystemService(Context.CLIPBOARD_SERVICE);
        if (cm == null || !cm.hasPrimaryClip() || cm.getPrimaryClip().getItemCount() == 0) return "";
        CharSequence s = cm.getPrimaryClip().getItemAt(0).coerceToText(activity);
        return s == null ? "" : s.toString();
    }
}
