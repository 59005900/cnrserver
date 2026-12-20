package com.unity.channel.sdk;

public interface PurchaseCallback {
    void onPurchaseFinished(String purchaseInfo);
    void onPurchaseFailed(String message, String purchaseInfo);
    void onPurchaseRepeated(String productCode);
    void onReceiptValidated(String receipt);
    void onPurchaseConfirm(String productCode);
}
