package com.barros.viewer;

import android.app.Activity;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.pdf.PdfRenderer;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.view.GestureDetector;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** One page of the electrical drawing, with pinch zoom and previous / next page. */
public class DrawingActivity extends Activity {
    private static final int LONG_SIDE = 3400;      // pixels of the rendered page
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private PageView view;
    private TextView label;
    private String machine, folder;
    private int page, count, wanted;
    private PdfRenderer pdf;                        // used only on the worker

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        folder = "manuals".equals(getIntent().getStringExtra("folder")) ? "manuals" : "drawings";
        machine = String.valueOf(getIntent().getStringExtra("machine"));
        if (!machine.matches("manuals".equals(folder) ? "[A-Za-z0-9_.-]+" : "SV\\d+")) { finish(); return; }
        page = state != null ? state.getInt("page") : getIntent().getIntExtra("page", 1);
        LinearLayout root = new LinearLayout(this), bar = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        bar.setBackgroundColor(0xFF10151D);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        label = new TextView(this);
        label.setTextColor(Color.WHITE);
        label.setTextSize(15);
        label.setGravity(Gravity.CENTER);
        bar.addView(button("Back", new View.OnClickListener() { public void onClick(View v) { finish(); } }));
        bar.addView(label, new LinearLayout.LayoutParams(0, -2, 1));
        bar.addView(button("Prev", new View.OnClickListener() { public void onClick(View v) { show(page - 1); } }));
        bar.addView(button("Next", new View.OnClickListener() { public void onClick(View v) { show(page + 1); } }));
        bar.addView(button("\u2212", new View.OnClickListener() { public void onClick(View v) { view.step(1 / 1.6f); } }));
        bar.addView(button("+", new View.OnClickListener() { public void onClick(View v) { view.step(1.6f); } }));
        view = new PageView(this);
        root.addView(bar, new LinearLayout.LayoutParams(-1, -2));
        root.addView(view, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        show(page);
    }

    private Button button(String text, View.OnClickListener action) {
        Button b = new Button(this, null, android.R.attr.borderlessButtonStyle);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(Color.WHITE);
        b.setMinimumWidth(0);
        b.setMinWidth(0);
        int side = Math.round(10 * getResources().getDisplayMetrics().density);
        b.setPadding(side, side, side, side);
        b.setOnClickListener(action);
        return b;
    }

    private void show(int n) {
        if (n < 1 || (count > 0 && n > count)) return;
        page = wanted = n;
        label.setText(machine + "  ...");
        final int target = n;
        worker.execute(new Runnable() { public void run() { render(target); } });
    }

    private void render(final int n) {
        if (n != wanted) return;                    // a newer page was asked for
        Bitmap made = null;
        String problem = null;
        try {
            if (pdf == null) pdf = new PdfRenderer(ParcelFileDescriptor.open(copy(), ParcelFileDescriptor.MODE_READ_ONLY));
            if (n > pdf.getPageCount()) problem = "page " + n + " is not in this drawing";
            else {
                PdfRenderer.Page p = pdf.openPage(n - 1);
                float k = (float) LONG_SIDE / Math.max(p.getWidth(), p.getHeight());
                made = Bitmap.createBitmap(Math.max(1, Math.round(p.getWidth() * k)), Math.max(1, Math.round(p.getHeight() * k)), Bitmap.Config.ARGB_8888);
                made.eraseColor(Color.WHITE);
                p.render(made, null, null, PdfRenderer.Page.RENDER_MODE_FOR_DISPLAY);
                p.close();
            }
        } catch (IOException | RuntimeException | OutOfMemoryError e) {
            problem = "the drawing could not be opened";
        }
        final Bitmap b = made;
        final String text = problem;
        final int pages = pdf == null ? 0 : pdf.getPageCount();
        runOnUiThread(new Runnable() {
            public void run() {
                if (n != wanted || isFinishing()) return;
                count = pages;
                label.setText(machine + "  " + (text != null ? text : n + " / " + pages));
                view.set(b);
            }
        });
    }

    /** PdfRenderer needs a real file: the last opened drawing is kept in the cache of the app. */
    private File copy() throws IOException {
        File dir = new File(getCacheDir(), folder);
        if (!dir.isDirectory() && !dir.mkdirs()) throw new IOException("cache");
        long version;
        try { version = getPackageManager().getPackageInfo(getPackageName(), 0).lastUpdateTime; } catch (Exception e) { version = 0; }
        File f = new File(dir, machine + "_" + version + ".pdf");
        if (f.exists()) return f;
        File[] others = dir.listFiles();
        if (others != null) for (File o : others) o.delete();
        File tmp = new File(dir, "copy.tmp");
        try (InputStream in = getAssets().open(folder + "/" + machine + ".pdf"); OutputStream out = new FileOutputStream(tmp)) {
            byte[] buf = new byte[1 << 16];
            for (int n; (n = in.read(buf)) > 0; ) out.write(buf, 0, n);
        }
        if (!tmp.renameTo(f)) throw new IOException("cache");
        return f;
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putInt("page", page);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        worker.execute(new Runnable() { public void run() { if (pdf != null) { pdf.close(); pdf = null; } } });
        worker.shutdown();
    }

    /** Bitmap with drag, pinch and double tap. */
    private static class PageView extends View {
        private final Matrix matrix = new Matrix();
        private final Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
        private final ScaleGestureDetector pinch;
        private final GestureDetector drag;
        private Bitmap bitmap;
        private float scale = 1, fit = 1, x, y;

        PageView(Context c) {
            super(c);
            setBackgroundColor(0xFFCFD7E0);
            pinch = new ScaleGestureDetector(c, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
                @Override public boolean onScale(ScaleGestureDetector d) { zoom(d.getScaleFactor(), d.getFocusX(), d.getFocusY()); return true; }
            });
            drag = new GestureDetector(c, new GestureDetector.SimpleOnGestureListener() {
                @Override public boolean onDown(MotionEvent e) { return true; }
                @Override public boolean onScroll(MotionEvent a, MotionEvent b, float dx, float dy) { x -= dx; y -= dy; place(); return true; }
                @Override public boolean onDoubleTap(MotionEvent e) { if (scale > fit * 1.5f) fitPage(); else zoom(3, e.getX(), e.getY()); return true; }
            });
        }

        void set(Bitmap b) {
            bitmap = b;                             // the old one is freed by the garbage collector
            fitPage();
        }

        private void fitPage() {
            if (bitmap != null && getWidth() > 0) {
                fit = Math.min((float) getWidth() / bitmap.getWidth(), (float) getHeight() / bitmap.getHeight());
                scale = fit; x = y = 0;
            }
            place();
        }

        void step(float f) { zoom(f, getWidth() / 2f, getHeight() / 2f); }

        private void zoom(float f, float cx, float cy) {
            float next = Math.max(fit, Math.min(3f, scale * f)), k = next / scale;
            x = cx - (cx - x) * k; y = cy - (cy - y) * k; scale = next;
            place();
        }

        private float hold(float at, float size, float room) { return size <= room ? (room - size) / 2 : Math.max(room - size, Math.min(0, at)); }

        private void place() {
            if (bitmap != null) {
                x = hold(x, bitmap.getWidth() * scale, getWidth()); y = hold(y, bitmap.getHeight() * scale, getHeight());
                matrix.setScale(scale, scale); matrix.postTranslate(x, y);
            }
            invalidate();
        }

        @Override protected void onSizeChanged(int w, int h, int ow, int oh) { fitPage(); }
        @Override protected void onDraw(Canvas c) { super.onDraw(c); if (bitmap != null) c.drawBitmap(bitmap, matrix, paint); }
        @Override public boolean onTouchEvent(MotionEvent e) { pinch.onTouchEvent(e); if (!pinch.isInProgress()) drag.onTouchEvent(e); return true; }
    }
}
