package ir.lotfolahi.art;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.DialogInterface;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.print.PrintAttributes;
import android.print.PrintManager;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.DownloadListener;
import android.webkit.JavascriptInterface;
import android.webkit.JsResult;
import android.telephony.SmsManager;
import android.webkit.URLUtil;
import android.webkit.ValueCallback;
import android.webkit.WebResourceResponse;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;

/**
 * اپ اندروید آموزشگاه هنرهای تجسمی مهدیه لطف‌اللهی.
 * سامانه‌ی تحت وب را در یک WebView امن باز می‌کند؛ آدرس سرور در Config.APP_URL هنگام ساخت قرار می‌گیرد.
 */
public class MainActivity extends Activity {

    private static final int GREEN = Color.parseColor("#2E4A23");
    private static final int CREAM = Color.parseColor("#FBF5E3");
    private static final int ORANGE = Color.parseColor("#E0592A");

    private WebView web;
    private ProgressBar progress;
    private LinearLayout errorView;
    private String appHost;
    private static final String LOCAL_HOST = "app.lotfolahi.local";
    private static final int REQ_SMS = 41;
    private static final int REQ_FILE = 42;
    private String pendingSms;
    private ValueCallback<Uri[]> fileCallback;
    private static final Map<String, String> MIME = new HashMap<String, String>();

    static {
        MIME.put("html", "text/html");
        MIME.put("js", "application/javascript");
        MIME.put("css", "text/css");
        MIME.put("png", "image/png");
        MIME.put("jpg", "image/jpeg");
        MIME.put("svg", "image/svg+xml");
        MIME.put("woff2", "font/woff2");
        MIME.put("json", "application/json");
        MIME.put("ico", "image/x-icon");
        MIME.put("txt", "text/plain");
    }

    @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        appHost = LOCAL_HOST;

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(CREAM);

        web = new WebView(this);
        web.setBackgroundColor(CREAM);
        root.addView(web, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progress.setMax(100);
        progress.setIndeterminate(false);
        if (Build.VERSION.SDK_INT >= 21) {
            progress.setProgressTintList(android.content.res.ColorStateList.valueOf(ORANGE));
        }
        FrameLayout.LayoutParams pp = new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(4));
        pp.gravity = Gravity.TOP;
        root.addView(progress, pp);

        errorView = buildErrorView();
        errorView.setVisibility(View.GONE);
        root.addView(errorView, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        setContentView(root);

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setTextZoom(100);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        if (Build.VERSION.SDK_INT >= 23) s.setOffscreenPreRaster(true);
        web.setLayerType(View.LAYER_TYPE_HARDWARE, null);
        s.setUserAgentString(s.getUserAgentString() + " LotfolahiArtApp/" + Config.VERSION);

        CookieManager cm = CookieManager.getInstance();
        cm.setAcceptCookie(true);
        cm.setAcceptThirdPartyCookies(web, false);

        web.addJavascriptInterface(new Bridge(), "AndroidBridge");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return handleUrl(url);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return handleUrl(request.getUrl().toString());
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri u = request.getUrl();
                if (!LOCAL_HOST.equals(u.getHost())) return null;
                String path = u.getPath();
                if (path == null || path.equals("/") || path.isEmpty()) path = "/index.html";
                if (path.contains("..")) return null;
                try {
                    InputStream in = getAssets().open("www" + path);
                    String ext = path.substring(path.lastIndexOf('.') + 1).toLowerCase();
                    String mime = MIME.containsKey(ext) ? MIME.get(ext) : "application/octet-stream";
                    WebResourceResponse r = new WebResourceResponse(mime, "UTF-8", in);
                    Map<String, String> h = new HashMap<String, String>();
                    h.put("Cache-Control", "no-cache");
                    r.setResponseHeaders(h);
                    return r;
                } catch (Exception e) {
                    return null;
                }
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                progress.setVisibility(View.GONE);
                CookieManager.getInstance().flush();
            }

            @SuppressWarnings("deprecation")
            @Override
            public void onReceivedError(WebView view, int errorCode, String description, String failingUrl) {
                if (Build.VERSION.SDK_INT < 23) showError();
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) showError();
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView view, int newProgress) {
                progress.setVisibility(newProgress < 100 ? View.VISIBLE : View.GONE);
                progress.setProgress(newProgress);
            }

            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> cb, FileChooserParams params) {
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("image/*");
                try {
                    startActivityForResult(Intent.createChooser(i, "انتخاب عکس رسید"), REQ_FILE);
                } catch (ActivityNotFoundException e) {
                    fileCallback = null;
                    toast("برنامه‌ای برای انتخاب عکس پیدا نشد.");
                    return false;
                }
                return true;
            }

            @Override
            public boolean onJsAlert(WebView view, String url, String message, final JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setMessage(message)
                        .setCancelable(false)
                        .setPositiveButton("باشه", new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int w) { result.confirm(); }
                        }).show();
                return true;
            }

            @Override
            public boolean onJsConfirm(WebView view, String url, String message, final JsResult result) {
                new AlertDialog.Builder(MainActivity.this)
                        .setMessage(message)
                        .setCancelable(true)
                        .setOnCancelListener(new DialogInterface.OnCancelListener() {
                            public void onCancel(DialogInterface d) { result.cancel(); }
                        })
                        .setPositiveButton("تأیید", new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int w) { result.confirm(); }
                        })
                        .setNegativeButton("انصراف", new DialogInterface.OnClickListener() {
                            public void onClick(DialogInterface d, int w) { result.cancel(); }
                        }).show();
                return true;
            }
        });

        web.setDownloadListener(new DownloadListener() {
            @Override
            public void onDownloadStart(String url, String userAgent, String contentDisposition, String mimeType, long len) {
                download(url, userAgent, contentDisposition, mimeType);
            }
        });

        if (savedInstanceState != null) {
            web.restoreState(savedInstanceState);
        } else {
            web.loadUrl(Config.APP_ORIGIN + "/index.html");
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_FILE && fileCallback != null) {
            Uri[] res = null;
            if (resultCode == RESULT_OK && data != null && data.getData() != null) res = new Uri[]{data.getData()};
            fileCallback.onReceiveValue(res);
            fileCallback = null;
        }
    }

    // ---------------- پیامک از سیم‌کارت گوشی ----------------
    private void smsStart(String json) {
        if (Build.VERSION.SDK_INT >= 23 && checkSelfPermission(Manifest.permission.SEND_SMS) != PackageManager.PERMISSION_GRANTED) {
            pendingSms = json;
            requestPermissions(new String[]{Manifest.permission.SEND_SMS}, REQ_SMS);
            return;
        }
        smsSend(json);
    }

    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(requestCode, permissions, results);
        if (requestCode != REQ_SMS || pendingSms == null) return;
        String json = pendingSms;
        pendingSms = null;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) smsSend(json);
        else smsOpenApp(json);
    }

    /** اگر اجازه‌ی پیامک داده نشد: برنامه‌ی پیامک گوشی با گیرنده‌ها و متن باز می‌شود. */
    private void smsOpenApp(String json) {
        try {
            JSONArray a = new JSONArray(json);
            StringBuilder nums = new StringBuilder();
            String body = "";
            for (int i = 0; i < a.length(); i++) {
                JSONObject o = a.getJSONObject(i);
                if (nums.length() > 0) nums.append(';');
                nums.append(o.optString("phone"));
                if (i == 0) body = o.optString("text");
            }
            Intent it = new Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:" + nums));
            it.putExtra("sms_body", body);
            startActivity(it);
            smsResult("{\"mode\":\"app\"}");
        } catch (Exception e) {
            smsResult("{\"error\":\"برنامه‌ی پیامک گوشی باز نشد.\"}");
        }
    }

    private void smsSend(final String json) {
        new Thread(new Runnable() {
            public void run() {
                int sent = 0, failed = 0;
                try {
                    JSONArray a = new JSONArray(json);
                    @SuppressWarnings("deprecation")
                    SmsManager sm = SmsManager.getDefault();
                    for (int i = 0; i < a.length(); i++) {
                        JSONObject o = a.getJSONObject(i);
                        try {
                            ArrayList<String> parts = sm.divideMessage(o.optString("text"));
                            sm.sendMultipartTextMessage(o.optString("phone"), null, parts, null, null);
                            sent++;
                        } catch (Exception e) {
                            failed++;
                        }
                        try { Thread.sleep(350); } catch (InterruptedException ignored) { }
                    }
                } catch (Exception e) {
                    failed++;
                }
                smsResult("{\"mode\":\"sim\",\"sent\":" + sent + ",\"failed\":" + failed + "}");
            }
        }).start();
    }

    private void smsResult(final String json) {
        new Handler(Looper.getMainLooper()).post(new Runnable() {
            public void run() {
                web.evaluateJavascript("window.__smsResult && window.__smsResult('" + json.replace("'", "\\'") + "')", null);
            }
        });
    }

    /** true = بیرون از اپ باز شود */
    private boolean handleUrl(String url) {
        Uri u = Uri.parse(url);
        String scheme = u.getScheme() == null ? "" : u.getScheme().toLowerCase();
        String host = u.getHost() == null ? "" : u.getHost().toLowerCase();
        if (scheme.equals("http") || scheme.equals("https")) {
            boolean inApp = host.equals(LOCAL_HOST) || host.endsWith("zarinpal.com");
            if (inApp) return false;
            openExternal(u);
            return true;
        }
        if (scheme.equals("intent")) {
            try {
                Intent i = Intent.parseUri(url, Intent.URI_INTENT_SCHEME);
                i.addCategory(Intent.CATEGORY_BROWSABLE);
                i.setComponent(null);
                i.setSelector(null);
                startActivity(i);
            } catch (Exception e) {
                toast("برنامه‌ای برای باز کردن این لینک پیدا نشد.");
            }
            return true;
        }
        openExternal(u); // tel:, mailto:, sms:, ...
        return true;
    }

    private void openExternalUri(Uri u) {
        openExternal(u);
    }

    private void openExternal(Uri u) {
        try {
            startActivity(new Intent(Intent.ACTION_VIEW, u));
        } catch (ActivityNotFoundException e) {
            toast("برنامه‌ای برای باز کردن این لینک پیدا نشد.");
        }
    }

    private void download(String url, String ua, String cd, String mime) {
        if (Build.VERSION.SDK_INT < 29) { // بدون مجوز حافظه، در مرورگر دانلود شود
            openExternal(Uri.parse(url));
            return;
        }
        try {
            String name = URLUtil.guessFileName(url, cd, mime);
            DownloadManager.Request r = new DownloadManager.Request(Uri.parse(url));
            r.addRequestHeader("Cookie", CookieManager.getInstance().getCookie(url));
            r.addRequestHeader("User-Agent", ua);
            r.setMimeType(mime);
            r.setTitle(name);
            r.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
            r.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name);
            DownloadManager dm = (DownloadManager) getSystemService(Context.DOWNLOAD_SERVICE);
            dm.enqueue(r);
            toast("دانلود شروع شد: " + name);
        } catch (Exception e) {
            toast("دانلود انجام نشد.");
        }
    }

    private void showError() {
        progress.setVisibility(View.GONE);
        errorView.setVisibility(View.VISIBLE);
        web.setVisibility(View.INVISIBLE);
    }

    private void retry() {
        errorView.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        String cur = web.getUrl();
        if (cur == null || cur.startsWith("about:") || cur.startsWith("data:")) web.loadUrl(Config.APP_ORIGIN + "/index.html");
        else web.reload();
    }

    private LinearLayout buildErrorView() {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER);
        l.setBackgroundColor(CREAM);
        l.setPadding(dp(32), dp(32), dp(32), dp(32));

        TextView title = new TextView(this);
        title.setText("اتصال برقرار نشد");
        title.setTextColor(GREEN);
        title.setTextSize(20);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        title.setGravity(Gravity.CENTER);
        l.addView(title);

        TextView msg = new TextView(this);
        msg.setText("لطفاً اتصال اینترنت را بررسی کنید و دوباره تلاش کنید.");
        msg.setTextColor(Color.parseColor("#727A66"));
        msg.setTextSize(15);
        msg.setGravity(Gravity.CENTER);
        msg.setPadding(0, dp(10), 0, dp(20));
        l.addView(msg);

        Button b = new Button(this);
        b.setText("تلاش دوباره");
        b.setTextColor(CREAM);
        b.setBackgroundColor(GREEN);
        b.setAllCaps(false);
        b.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) { retry(); }
        });
        l.addView(b, new LinearLayout.LayoutParams(dp(200), dp(48)));
        return l;
    }

    private class Bridge {
        @JavascriptInterface
        public void sendSms(final String json) {
            runOnUiThread(new Runnable() {
                public void run() { smsStart(json); }
            });
        }

        @JavascriptInterface
        public void openExternal(final String url) {
            runOnUiThread(new Runnable() {
                public void run() { openExternalUri(Uri.parse(url)); }
            });
        }

        @JavascriptInterface
        public void copy(final String text) {
            runOnUiThread(new Runnable() {
                public void run() {
                    ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                    cm.setPrimaryClip(ClipData.newPlainText("text", text));
                }
            });
        }

        @JavascriptInterface
        public void setBarColor(final String hex) {
            runOnUiThread(new Runnable() {
                public void run() {
                    try {
                        int c = Color.parseColor(hex);
                        if (Build.VERSION.SDK_INT >= 21) getWindow().setStatusBarColor(c);
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        @JavascriptInterface
        public void print() {
            runOnUiThread(new Runnable() {
                public void run() {
                    PrintManager pm = (PrintManager) getSystemService(Context.PRINT_SERVICE);
                    String job = "رسید آموزشگاه";
                    pm.print(job, web.createPrintDocumentAdapter(job), new PrintAttributes.Builder().build());
                }
            });
        }
    }

    private int dp(int v) {
        return (int) (v * getResources().getDisplayMetrics().density + 0.5f);
    }

    private void toast(String m) {
        Toast.makeText(this, m, Toast.LENGTH_LONG).show();
    }

    @Override
    public void onBackPressed() {
        if (errorView.getVisibility() == View.VISIBLE) {
            super.onBackPressed();
        } else if (web.canGoBack()) {
            web.goBack();
        } else {
            super.onBackPressed();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    protected void onPause() {
        super.onPause();
        CookieManager.getInstance().flush();
        web.onPause();
    }

    @Override
    protected void onResume() {
        super.onResume();
        web.onResume();
    }

    @Override
    protected void onDestroy() {
        if (web != null) {
            web.destroy();
        }
        super.onDestroy();
    }
}
