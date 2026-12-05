# ساختار پایگاه داده

پایگاه داده‌ی پیش‌فرض **SQLite** (فایل `data/artschool.db`) است که برای یک آموزشگاه کاملاً کافی است. مدل‌ها با SQLAlchemy نوشته شده‌اند و با تغییر `DATABASE_URL` می‌توان بدون تغییر کد به PostgreSQL مهاجرت کرد.

همه‌ی مبالغ به **تومان** و به صورت عدد صحیح ذخیره می‌شوند. تاریخ‌ها میلادی ذخیره و شمسی نمایش داده می‌شوند.

## نمودار ارتباط جداول

```mermaid
erDiagram
    users ||--o| students : "حساب ورود هنرجو"
    users ||--o{ classes : "استاد"
    courses ||--o{ classes : "درس"
    students ||--o{ enrollments : ""
    classes ||--o{ enrollments : ""
    enrollments ||--o{ payments : ""
    enrollments ||--o{ online_payments : ""
    classes ||--o{ class_sessions : "جلسه"
    class_sessions ||--o{ attendance : ""
    students ||--o{ attendance : ""
    students ||--o{ evaluations : ""
    classes ||--o{ evaluations : ""
    classes ||--o{ announcements : "اطلاعیه کلاس"
    users ||--o{ audit_logs : ""
```

## جدول‌ها

| جدول | کاربرد | فیلدهای مهم |
|---|---|---|
| `users` | همه‌ی حساب‌های ورود | `username` (یکتا)، `role` = admin/secretary/teacher/student، `password_hash` (PBKDF2)، `is_active`، `must_change_password`، `session_version` (با تغییر رمز همه‌ی نشست‌های قبلی باطل می‌شوند)، `is_demo` |
| `students` | پرونده‌ی هنرجو | نام، موبایل، ولی، تاریخ تولد، کد ملی، `status`، `user_id` (اختیاری — هنرجو می‌تواند بدون حساب ورود هم ثبت شود) |
| `courses` | تعریف درس (مثلاً «رنگ روغن») | `default_fee`، `default_sessions` |
| `classes` | یک گروه برگزارشده از یک درس | `course_id`، `teacher_id`، `weekdays` (۰=شنبه…۶=جمعه)، ساعت، تاریخ شروع/پایان، `capacity`، `fee`، `status` = open/running/finished/canceled |
| `enrollments` | ثبت‌نام هنرجو در کلاس | `fee`، `discount`، `status` = active/withdrawn/completed — یکتا بر اساس (هنرجو، کلاس) |
| `payments` | پرداخت‌های دریافتی | `amount`، `method` = cash/card/pos/transfer/online، `paid_at`، `reference`، `recorded_by` |
| `online_payments` | تراکنش‌های درگاه | `authority`، `ref_id`، `status` = pending/paid/failed، `payment_id` پس از تأیید |
| `class_sessions` | هر جلسه‌ی برگزارشده | `date` (یکتا برای هر کلاس)، `topic`، `status` = held/canceled |
| `attendance` | حضور هر هنرجو در هر جلسه | `status` = present/absent/late/excused — یکتا بر اساس (جلسه، هنرجو) |
| `evaluations` | ارزشیابی استاد | `score` (از ۲۰، اختیاری)، `comment` |
| `announcements` | اطلاعیه‌ها | `audience` = all/staff/teachers/students/class |
| `sms_logs` | گزارش هر پیامک | `status` = sent/failed/disabled |
| `audit_logs` | گزارش فعالیت کاربران | `action`، `details`، `ip` |
| `login_attempts` | محدودسازی تلاش ورود | ۵ تلاش ناموفق برای هر نام کاربری یا ۱۰ برای هر IP در ۱۵ دقیقه |
| `settings` | تنظیمات قابل‌ویرایش (اطلاعات برند) | `key`، `value` |

## محاسبه‌ی مالی

مانده‌ی هر ثبت‌نام همیشه محاسبه می‌شود و جایی ذخیره نمی‌شود تا هرگز ناهمخوان نشود:

```
قابل پرداخت = fee − discount
مانده       = قابل پرداخت − مجموع payments
```

## داده‌ی آزمایشی

ستون `is_demo` روی کاربران، هنرجویان، درس‌ها، کلاس‌ها، ثبت‌نام‌ها، پرداخت‌ها و اطلاعیه‌ها هست. داده‌ی آزمایشی در نامش «(آزمایشی)» دارد، با برچسب راه‌راه زرد نمایش داده می‌شود، رسیدش مُهر «فاقد اعتبار» دارد و با `artschool purge-demo` یا از پنل مدیر یکجا پاک می‌شود، بدون دست‌زدن به داده‌ی واقعی.

## توسعه در آینده

جدول‌ها با `create_all` ساخته می‌شوند و نسخه‌ی ساختار در `settings.schema_version` ثبت است. برای تغییرات بعدی ساختار، استفاده از Alembic توصیه می‌شود.
