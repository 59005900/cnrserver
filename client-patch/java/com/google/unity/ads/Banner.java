package com.google.unity.ads;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class Banner {
    public Banner(Activity activity, UnityAdListener listener) { StubLog.call("Banner.<init>"); }
    public void create(String adUnitId, Object adSize, int positionCode) { StubLog.call("Banner.create"); }
    public void create(String adUnitId, Object adSize, int x, int y) { StubLog.call("Banner.create"); }
    public void loadAd(Object request) { StubLog.call("Banner.loadAd"); }
    public void show() { StubLog.call("Banner.show"); }
    public void hide() { StubLog.call("Banner.hide"); }
    public void destroy() { StubLog.call("Banner.destroy"); }
    public float getHeightInPixels() { StubLog.call("Banner.getHeightInPixels"); return 0f; }
    public float getWidthInPixels() { StubLog.call("Banner.getWidthInPixels"); return 0f; }
    public void setPosition(int positionCode) { StubLog.call("Banner.setPosition"); }
    public void setPosition(int x, int y) { StubLog.call("Banner.setPosition"); }
    public String getMediationAdapterClassName() { StubLog.call("Banner.getMediationAdapterClassName"); return ""; }
}
