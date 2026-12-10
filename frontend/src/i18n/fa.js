// Persian (RTL). Covers the public self-test, its results and leaderboard,
// and the embed widget only. The research study is offered in English and
// Spanish only; any missing key falls back to English.
import tasks from './tasks.fa'
import selftest from './selftest.fa'
import leaderboard from './leaderboard.fa'

export default {
  tasks,
  selftest,
  leaderboard,
  timer: {
    sec: 'ثانیه',
  },
  perceptual: {
    original: 'اصلی',
    selectMatch: 'مورد مشابه را انتخاب کنید',
    option: 'گزینهٔ {{n}}',
    submit: 'ارسال',
    loading: 'در حال بارگذاری چالش…',
  },
  reasoning: {
    placeholder: 'پاسخ شما',
    submit: 'ارسال',
  },
  error: {
    title: 'هنگام بارگذاری این چالش مشکلی پیش آمد.',
    desc: 'لطفاً دوباره تلاش کنید یا صفحه را تازه کنید.',
    retry: 'تلاش دوباره',
  },
  rateLimit: {
    message: 'درخواست‌ها بیش از حد است. لطفاً {{s}} ثانیهٔ دیگر دوباره تلاش کنید.',
  },
  widget: {
    title: 'بررسی انسان بودن',
    intro: 'یک معمای کوتاه را حل کنید تا نشان دهید یک انسان پشت این درخواست است.',
    start: 'انسان هستم — شروع',
    loading: 'در حال بارگذاری…',
    solve: 'پیش از تمام شدن زمان پاسخ دهید.',
    checking: 'در حال بررسی…',
    success: 'برای این ساعت تأیید شد.',
    again: 'درست نبود. معمای دیگری را امتحان کنید.',
    late: 'زمان تمام شد. معمای دیگری را امتحان کنید.',
    tryAgain: 'دوباره امتحان کنید',
    capped: 'این دستگاه یا شبکه در این ساعت به بیشترین تعداد مجاز هویت‌ها تأیید داده است.',
    noAttempts: 'برای این هویت در این ساعت تلاشی باقی نمانده است.',
    progress: '{{passed}} از {{quota}} معما حل شد',
    badSite: 'این ابزارک برای این وب‌سایت تنظیم نشده است.',
    error: 'مشکلی پیش آمد. لطفاً دوباره تلاش کنید.',
    textPuzzle: 'به جای آن یک معمای متنی',
    poweredBy: 'Human Challenge Oracle',
  },
  publicLang: {
    label: 'زبان',
  },
}
