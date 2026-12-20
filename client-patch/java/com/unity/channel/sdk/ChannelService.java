package com.unity.channel.sdk;

import org.cnrreforged.StubLog;

public final class ChannelService {
    private ChannelService() {}

    public static void init(android.app.Activity activity, AppInfo info, LoginCallback callback) { StubLog.call("ChannelService.init"); }
    public static void init(android.content.Context c, AppInfo info, LoginCallback callback) { StubLog.call("ChannelService.init"); }
    public static void login(android.app.Activity activity) { StubLog.call("ChannelService.login"); }
    public static void purchase(android.app.Activity activity, PurchaseInfo info, PurchaseCallback callback) { StubLog.call("ChannelService.purchase"); }
    public static void purchase(android.app.Activity activity, String productCode, String gameOrderId, PurchaseCallback callback) { StubLog.call("ChannelService.purchase"); }
    public static void confirmPurchase(android.app.Activity activity, PurchaseInfo info, PurchaseCallback callback) { StubLog.call("ChannelService.confirmPurchase"); }
}
