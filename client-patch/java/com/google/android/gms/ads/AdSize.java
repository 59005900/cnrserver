package com.google.android.gms.ads;

import org.cnrreforged.StubLog;

public class AdSize {
    public static final int FULL_WIDTH = -1;
    public static final int AUTO_HEIGHT = -2;
    public static final AdSize BANNER = new AdSize(320, 50);
    public static final AdSize FULL_BANNER = new AdSize(468, 60);
    public static final AdSize LARGE_BANNER = new AdSize(320, 100);
    public static final AdSize LEADERBOARD = new AdSize(728, 90);
    public static final AdSize MEDIUM_RECTANGLE = new AdSize(300, 250);
    public static final AdSize WIDE_SKYSCRAPER = new AdSize(160, 600);
    public static final AdSize SMART_BANNER = new AdSize(-1, -2);

    private final int width;
    private final int height;

    public AdSize(int width, int height) {
        this.width = width;
        this.height = height;
        StubLog.call("AdSize.<init>");
    }

    public int getWidth() { return width; }
    public int getHeight() { return height; }
    public int getWidthInPixels(Object context) { return width; }
    public int getHeightInPixels(Object context) { return height; }
}
