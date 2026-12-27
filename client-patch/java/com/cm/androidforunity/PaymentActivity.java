package com.cm.androidforunity;

import android.app.Activity;
import org.cnrreforged.StubLog;

public class PaymentActivity {
    public PaymentActivity() { StubLog.call("PaymentActivity.<init>"); }
    public static void init(Activity activity) { StubLog.call("PaymentActivity.init"); }
    public static void pay(Activity activity, String productId, String orderId, String ext) { StubLog.call("PaymentActivity.pay"); }
    public static boolean isAvailable() { StubLog.call("PaymentActivity.isAvailable"); return false; }
}
