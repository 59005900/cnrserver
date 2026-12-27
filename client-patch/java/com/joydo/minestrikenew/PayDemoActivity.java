package com.joydo.minestrikenew;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class PayDemoActivity {
    public PayDemoActivity() { StubLog.call("PayDemoActivity.<init>"); }
    public static void init(Activity activity) { StubLog.call("PayDemoActivity.init"); }
    public static void pay(Activity activity, String productId, String orderId) { StubLog.call("PayDemoActivity.pay"); }
    public static boolean isSupported() { StubLog.call("PayDemoActivity.isSupported"); return false; }
}
