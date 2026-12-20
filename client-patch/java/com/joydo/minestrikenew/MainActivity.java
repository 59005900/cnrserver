package com.joydo.minestrikenew;

import org.cnrreforged.StubLog;

public class MainActivity {
    private static MainActivity instance;

    public static MainActivity GetInstance(String appId) {
        StubLog.call("MainActivity.GetInstance", appId);
        if (instance == null) instance = new MainActivity();
        return instance;
    }

    public static MainActivity GetInstance() {
        return GetInstance("");
    }

    public boolean IsWxPaySupported() {
        return false;
    }

    public void WxPay(String partnerId, String prepayId, String pkg, String nonceStr, String timeStamp, String sign) {
        StubLog.call("MainActivity.WxPay", partnerId, prepayId);
    }

    public void WxPay(String partnerId, String prepayId, String pkg, String nonceStr, String timeStamp, String sign,
                      String gameObject) {
        StubLog.call("MainActivity.WxPay", partnerId, prepayId, gameObject);
    }
}
