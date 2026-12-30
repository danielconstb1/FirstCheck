package com.barros.viewer;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.IOException;

/** Shows the pages stored in the app. No internet permission, nothing is written to a PLC or to the source files. */
public class MainActivity extends Activity {
    private static final String HOME = "file:///android_asset/www/index.html";
    private WebView web;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        web.setBackgroundColor(0xFF000000);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);         // favorites and recent alarms, on this device only
        s.setAllowContentAccess(false);
        s.setAllowFileAccess(false);          // pages in android_asset still open
        s.setBlockNetworkLoads(true);
        s.setTextZoom(100);
        web.addJavascriptInterface(new Bridge(), "BarrosApp");
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return !r.getUrl().toString().startsWith(HOME);
            }
        });
        setContentView(web);
        if (state == null || web.restoreState(state) == null) web.loadUrl(HOME);
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }

    /** Local viewer actions. */
    private class Bridge {
        @JavascriptInterface
        public void copyLocation(String label) {
            if (label == null || label.length() > 1024) return;
            runOnUiThread(() -> {
                android.content.ClipboardManager clipboard = (android.content.ClipboardManager)getSystemService(CLIPBOARD_SERVICE);
                clipboard.setPrimaryClip(android.content.ClipData.newPlainText("Location", label));
            });
        }
        @JavascriptInterface
        public boolean hasDrawing(String machine) {
            if (machine == null || !machine.matches("SV\\d+")) return false;
            try {
                for (String n : getAssets().list("drawings")) if (n.equals(machine + ".pdf")) return true;
            } catch (IOException e) { /* same as not there */ }
            return false;
        }

        @JavascriptInterface
        public void openDrawing(String machine, int page) {
            if (hasDrawing(machine)) startActivity(new Intent(MainActivity.this, DrawingActivity.class).putExtra("machine", machine).putExtra("page", page));
        }

        @JavascriptInterface
        public boolean hasManual(String id) {
            if (id == null || !id.matches("[A-Za-z0-9_.-]+")) return false;
            try {
                String[] list = getAssets().list("manuals");
                if (list != null) for (String n : list) if (n.equals(id + ".pdf")) return true;
            } catch (IOException e) { /* same as not there */ }
            return false;
        }

        @JavascriptInterface
        public void openManual(String id, int page) {
            if (hasManual(id)) startActivity(new Intent(MainActivity.this, DrawingActivity.class).putExtra("folder", "manuals").putExtra("machine", id).putExtra("page", page));
        }
    }
}
