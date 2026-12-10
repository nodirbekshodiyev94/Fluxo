/* =====================================================================
   Fluxo — rus tili lug'ati va tarjima qatlami (T5).
   Yagona joy: interfeys matnlari va server xabarlari tarjimasi shu yerda.
   Manba matnlar o'zbekcha; rus tili tanlansa sahifadagi matnlar lug'at
   (to'liq iboralar, andozalar) orqali almashtiriladi, yangi chizilgan
   elementlar MutationObserver bilan avtomatik tarjima qilinadi.
   Ma'lumotlar (rezervuar, mahsulot, odam nomlari) tarjima qilinmaydi.
   Yangi interfeys matni qo'shilsa — shu yerga ham qo'shing:
   tests/test_i18n.py tarjimasiz qolgan matnni topib, yiqiladi.
   ===================================================================== */
/* ===== RU tarjima qatlami (faqat UI matnlari; business logic'ga tegmaydi) ===== */
(function(){
const N = s => s.replace(/[‘’ʻʼ`]/g,"'").replace(/\s+/g,' ').trim();
const D = {
// Sidebar / sahifalar
"Boshqaruv paneli":"Панель управления","BOSHQARUV TIZIMI":"СИСТЕМА УПРАВЛЕНИЯ","Kirim":"Приход","Chiqim":"Расход","Kirim-chiqim":"Приход-расход",
"Avtotransport":"Автотранспорт","Vagon":"Вагон","Ishlab chiqarish":"Производство","Ishlab chiqarish operatsiyasi":"Производственная операция",
"Zavoddan (qurilmadan)":"С завода (с установки)","Zavodga (qurilmaga)":"На завод (на установку)","Ortiqcha":"Излишки","Kamomad":"Недостача (списание)",
"Inventarizatsiya":"Инвентаризация","Hisobotlar":"Отчёты","Moddiy hisobot":"Материальный отчёт","Smena harakati":"Движение за смену",
"Smena bo'yicha harakat":"Движение за смену","Realizatsiya":"Реализация","Ma'lumotnomalar":"Справочники","Ma'lumotnomalar (справочники)":"Справочники",
"Login sozlamalari":"Настройки входа","Login / parol sozlamalari":"Настройки логина / пароля","Tun/kun rejimi":"Ночной/дневной режим","Chiqish":"Выход",
// Rollar / login
"Administrator":"Администратор","Foydalanuvchi":"Пользователь","Foydalanuvchilar":"Пользователи","Mehmon":"Гость","Rolingizni tanlang":"Выберите роль",
"Login va parolni kiriting":"Введите логин и пароль","Login":"Логин","Parol":"Пароль","Kirish":"Войти","Tizimga kirish":"Вход в систему","Orqaga":"Назад",
// Dashboard
"Bugungi kirim":"Приход за сегодня","Bugungi chiqim":"Расход за сегодня","Bugungi operatsiyalar":"Операции за сегодня","Operatsiyalar":"Операции",
"Rezervuarlar to'lganligi":"Заполненность резервуаров","Rezervuarlar holati":"Состояние резервуаров","So'nggi harakatlar":"Последние движения",
"Barcha bazalar bo'yicha real vaqt hisob-kitobi (kirim − chiqim)":"Расчёт в реальном времени по всем базам (приход − расход)",
"Smena boshqaruvi":"Управление сменой","Smena yopiq":"Смена закрыта","Smena ochish":"Открыть смену","Smenani yopish":"Закрыть смену",
"Qayta ochilgan smena":"Повторно открытая смена","Kirish / Davom ettirish":"Войти / Продолжить","Tasdiqlash va ochish":"Подтвердить и открыть",
"Admin tomonidan vaqtinchalik ruxsat berilgan yopiq smena(lar) — tanlang va kiring, ma'lumot kiritishni davom ettirasiz":"Закрытые смены, временно открытые администратором — выберите и войдите, чтобы продолжить ввод данных",
"Hujjat kiritishni boshlash uchun avval smenani oching":"Чтобы начать ввод документов, сначала откройте смену",
"Hali harakat yo'q — chap menyudan hujjat kiriting":"Движений пока нет — введите документ через левое меню","Bu smenada hujjat kiritilmagan":"В этой смене документы не вводились",
"Hali smena yo'q":"Смен пока нет","Bu neftbazada rezervuar yo'q":"На этой нефтебазе нет резервуаров","Tushirib olinmagan mahsulotlar":"Неразгруженные продукты",
"Yakuniy qoldiq":"Конечный остаток","Boshlang'ich qoldiq":"Начальный остаток","Yakuniy yo'ldagi qoldiq":"Конечный остаток в пути","Boshlang'ich yo'ldagi qoldiq":"Начальный остаток в пути",
"Qoldiq":"Остаток","ta hujjat":"док.","kg":"кг","Kg":"Кг","Faol":"Активна","Yopiq":"Закрыта","Ochiq":"Открыта","Ochilgan":"Открыта","Yopilgan":"Закрыта",
"Avto kirim":"Приход авто","Avto chiqim":"Расход авто","Vagon kirim":"Приход вагон","Vagon chiqim":"Расход вагон","Qurilmadan":"С установки","Qurilmaga":"На установку",
// Jadval / forma yorliqlari
"Sana":"Дата","Sana ↓":"Дата ↓","Sana (dan)":"Дата (с)","Sana (gacha)":"Дата (по)","Vaqt":"Время","Oy":"Месяц","Turi":"Тип","Baza":"База","Baza:":"База:","Neftbaza":"Нефтебаза",
"Nomenklatura":"Номенклатура","Nomenklatura nomi":"Наименование номенклатуры","Mahsulot (Nomenklatura)":"Продукт (номенклатура)","Smena":"Смена","Miqdor, kg":"Количество, кг",
"Izoh":"Примечание","F.I.Sh":"Ф.И.О.","Tashkilot":"Организация","Kontragent":"Контрагент","Avto":"Авто","Tank":"Резервуар","Zichlik":"Плотность","Harorat":"Температура",
"Operatsiya":"Операция","Yo'nalish":"Направление","Holati":"Статус","Muallif":"Автор","Nomi":"Наименование","Hujjat №":"Документ №","Hisobot №":"Отчёт №",
"Hujjat turi":"Тип документа","Hujjat ma'lumotlari":"Данные документа","Mas'ul shaxs":"Ответственное лицо","Biriktirilgan Neftbaza":"Закреплённая нефтебаза",
"Shaxsiy parol":"Личный пароль","Shaxsiy parol (smena tasdig'i uchun)":"Личный пароль (для подтверждения смены)","Parol (interfeysga kirish uchun)":"Пароль (для входа в интерфейс)",
"Yangi parol":"Новый пароль","Netto, kg":"Нетто, кг","Sig'imi, kg":"Вместимость, кг","Kamomad, kg":"Недостача, кг","Ortiqcha, kg":"Излишки, кг","Yo'qotish, kg":"Потери, кг",
"Sof farq, kg":"Чистая разница, кг","Olindi, kg":"Получено, кг","Sarflandi, kg":"Израсходовано, кг","Qabul qilingan, kg":"Принято, кг","Kirim qilindi, kg":"Оприходовано, кг",
"Farq (fakt − nakladnoy), kg":"Разница (факт − накладная), кг","Kamomad(-) / Ortiqcha(+), kg":"Недостача(-) / Излишки(+), кг","Ruxsat etilgan chegara (0.65%), kg":"Допустимый предел (0,65%), кг",
"Texnologik yo'qotish":"Технологические потери","Jami kirim":"Итого приход","Jami chiqim":"Итого расход","Jami kirim:":"Итого приход:","Jami chiqim:":"Итого расход:",
"KIRIM (JAMI)":"ПРИХОД (ИТОГО)","CHIQIM (JAMI)":"РАСХОД (ИТОГО)","JAMI":"ИТОГО","Jami / o'rtacha":"Итого / среднее","Jami olindi":"Итого получено","Jami sarflandi":"Итого израсходовано",
"Jami realizatsiya":"Итого реализация","Kirim (IN)":"Приход (IN)","Chiqim (OUT)":"Расход (OUT)","Kirim — mahsulot (Oprihodovano)":"Приход — продукт (оприходовано)",
"Chiqim — komponent (Izrasxodovano)":"Расход — компонент (израсходовано)","Qurilmaga berildi":"Передано на установку","Qurilmadan qabul":"Принято с установки",
"Boshlanish sanasi":"Дата начала","Tugash sanasi":"Дата окончания","Jadval turi":"Тип таблицы","Manba modul":"Модуль-источник","Sabab":"Причина","Tafsilot":"Детали",
"Yakuniy hisob-kitob (avtomatik)":"Итоговый расчёт (автоматически)","Asosiy ro'yxat (rezervuarlar)":"Основной список (резервуары)","Ro'yxat":"Список",
"Hisobdan chiqarish":"Списание","Realizatsiya — umumiy":"Реализация — общая","Inventarizatsiya jurnali":"Журнал инвентаризации","Harakatlar tarixi —":"История движений —",
// Select / empty state
"— tanlang —":"— выберите —","— Neftbazani tanlang —":"— Выберите нефтебазу —","— Barcha Neftbazalar —":"— Все нефтебазы —","— biriktirilmagan —":"— не закреплено —",
"Barchasi":"Все","Avval Neftbazani tanlang":"Сначала выберите нефтебазу","Avval Neftbaza va Rezervuarni tanlang":"Сначала выберите нефтебазу и резервуар",
"Hali yozuv yo'q":"Записей пока нет","Hali hujjat kiritilmagan":"Документы ещё не введены","Ma'lumot yo'q":"Нет данных","Hali element qo'shilmagan":"Элементы ещё не добавлены",
"Tanlangan filtrlar bo'yicha yozuv topilmadi":"По выбранным фильтрам записей не найдено","Ushbu mahsulot bo'yicha harakat topilmadi":"По этому продукту движений не найдено",
"Realizatsiyaga chiqim hali yo'q":"Расходов на реализацию пока нет","Ma'lumotnomada nomenklatura yo'q":"В справочнике нет номенклатуры","Ma'lumotlar yuklanmoqda…":"Загрузка данных…",
"Bu bo'limga faqat administrator kira oladi":"В этот раздел может войти только администратор","Ikki marta bosilgan mahsulot:":"Выбранный продукт:",
// Tugmalar
"Saqlash":"Сохранить","Bekor qilish":"Отмена","Tahrirlash":"Редактировать","O'chirish":"Удалить","Ko'rish":"Просмотр","Qidiruv":"Поиск","Qidirish":"Поиск","Filtr":"Фильтр",
"Filtrni tozalash":"Сбросить фильтр","Yopish":"Закрыть","Tasdiqlash":"Подтвердить","Qo'shish":"Добавить","Yangi element":"Новый элемент","Jurnalga qaytish":"Вернуться к журналу",
"Chop etish":"Печать","Excelga eksport":"Экспорт в Excel","Hisobotni ko'rsatish":"Показать отчёт","To'liq oynada":"На весь экран","Oynadan chiqish (Esc)":"Выйти из окна (Esc)",
"Ruxsat berish":"Разрешить","Qulflash":"Заблокировать","Kamomad kiritish":"Ввести недостачу","Ortiqcha kiritish":"Ввести излишки","Qatorni o'chirish":"Удалить строку",
"Saralash yo'nalishi":"Направление сортировки","Smena yopilgan":"Смена закрыта","Harakatlar tarixini ko'rish uchun ikki marta bosing":"Дважды нажмите для просмотра истории движений",
// Placeholder
"Qidirish uchun yozing…":"Введите текст для поиска…","Hujjat №, izoh, tank, tashkilot...":"Документ №, примечание, резервуар, организация...","Familiya Ism":"Фамилия Имя","Masalan, AI-92":"Например, AI-92",
// Modal / tasdiqlash
"Tasdiqlaysizmi?":"Вы подтверждаете?","Bu amalni bekor qilib bo'lmaydi.":"Это действие нельзя отменить.","Ha, o'chirish":"Да, удалить","Ha, chiqish":"Да, выйти","Tizimdan chiqmoqchimisiz?":"Выйти из системы?",
"Bu elementni o'chirmoqchimisiz?":"Удалить этот элемент?","Bu foydalanuvchini o'chirmoqchimisiz?":"Удалить этого пользователя?","Bu nomenklaturani o'chirmoqchimisiz?":"Удалить эту номенклатуру?",
"Bu yozuvni o'chirmoqchimisiz?":"Удалить эту запись?","Bu hujjatni o'chirmoqchimisiz? Bu amalni ortga qaytarib bo'lmaydi.":"Удалить этот документ? Это действие нельзя отменить.",
"Smenani yopmoqchimisiz? Yopilgandan so'ng ma'lumotlar admin ruxsatisiz o'zgartirilmaydi.":"Закрыть смену? После закрытия данные нельзя изменить без разрешения администратора.",
// Toast / validatsiya
"Saqlandi":"Сохранено","Qo'shildi":"Добавлено","O'chirildi":"Удалено","Smena qulflandi":"Смена заблокирована","Saqlashda xatolik":"Ошибка сохранения","Saqlashda xatolik yuz berdi":"При сохранении произошла ошибка",
"Asosiy maydonni to'ldiring":"Заполните основное поле","Barcha maydonlarni to'ldiring":"Заполните все поля","Login va parolni to'ldiring":"Заполните логин и пароль","Sana va Neftbazani to'ldiring":"Укажите дату и нефтебазу",
"Qiymat kiriting":"Введите значение","F.I.Sh kiriting":"Введите Ф.И.О.","Nomenklatura nomini kiriting":"Введите наименование номенклатуры","Rezervuar raqamini kiriting":"Введите номер резервуара",
"Neftbazani tanlang (majburiy)":"Выберите нефтебазу (обязательно)","Avval smenani oching":"Сначала откройте смену","Avval hisobotni ko'rsating":"Сначала сформируйте отчёт",
"Shaxsiy parol noto'g'ri":"Неверный личный пароль","Bunday login band":"Такой логин уже занят","Mehmon sifatida faqat ko'rish mumkin":"Гостю доступен только просмотр",
"Hozir allaqachon ochiq smena mavjud":"Уже есть открытая смена","Bu smenaga kirish muddati tugagan":"Срок доступа к этой смене истёк","Excel fayli yuklandi":"Файл Excel загружен",
"Bu neftbazada shunday nomenklatura allaqachon mavjud":"На этой нефтебазе такая номенклатура уже есть","Bunday tashkilot INNsi mavjud — qayta kiritish taqiqlangan":"Организация с таким ИНН уже есть — повторный ввод запрещён",
"Bu bo'limni faqat administrator boshqaradi":"Этим разделом управляет только администратор","Bu hujjat qulflangan smenaga tegishli":"Документ относится к заблокированной смене",
"Bu hujjat qulflangan smenaga tegishli — faqat admin ruxsat bersa o'chirish mumkin":"Документ относится к заблокированной смене — удаление возможно только с разрешения администратора",
"Bu hujjat qulflangan smenaga tegishli — faqat admin ruxsat bersa tahrirlash mumkin":"Документ относится к заблокированной смене — редактирование возможно только с разрешения администратора",
"Bu hujjatni o'chirishga ruxsatingiz yo'q":"У вас нет прав на удаление этого документа","Bu hujjatni tahrirlashga ruxsatingiz yo'q":"У вас нет прав на редактирование этого документа",
"Bu hujjatni tahrirlashga ruxsatingiz yo'q (smena yopilgan)":"У вас нет прав на редактирование этого документа (смена закрыта)",
"Faqat o'z Neftbazangizga tegishli mahsulotni o'chira olasiz":"Можно удалять только продукты своей нефтебазы","Faqat o'z Neftbazangizga tegishli mahsulotni tahrirlay olasiz":"Можно редактировать только продукты своей нефтебазы",
"Faqat o'z Neftbazangizga tegishli rezervuar saqlashingiz mumkin":"Можно сохранять только резервуары своей нефтебазы","Faqat o'z Neftbazangizga tegishli rezervuarni o'chira olasiz":"Можно удалять только резервуары своей нефтебазы",
"Faqat o'z Neftbazangizga tegishli rezervuarni tahrirlay olasiz":"Можно редактировать только резервуары своей нефтебазы",
// Ma'lumotnoma bo'limlari
"Neftbazalar":"Нефтебазы","Tashkilotlar":"Организации","Kontragentlar":"Контрагенты","Viloyatlar":"Области","Avtomobillar":"Автомобили","Pritseplar":"Прицепы","Haydovchilar":"Водители","Rezervuarlar":"Резервуары",
"Fluxo — Smena hisoboti":"Fluxo — Отчёт по смене","Fluxo — Moddiy hisobot":"Fluxo — Материальный отчёт",
// --- Qo'shimcha (to'liq audit): login, formalar, jurnallar, ma'lumotnomalar, sozlamalar, xabarlar ---
"Administrator sifatida kirish":"Вход администратора","Foydalanuvchi sifatida kirish":"Вход пользователя","Login yoki parol noto'g'ri":"Неверный логин или пароль",
"Yangi hujjat":"Новый документ","Hujjatni tahrirlash":"Редактирование документа","Yangi yozuv":"Новая запись","Yangi yozuv qo'shish":"Добавить запись",
"Yozuvni tahrirlash":"Редактирование записи","Yangi foydalanuvchi":"Новый пользователь","Yangi foydalanuvchi qo'shish":"Добавить пользователя",
"Foydalanuvchini tahrirlash":"Редактирование пользователя","Yangi mahsulot qo'shish":"Добавить продукт","Qator qo'shish":"Добавить строку","Yangilash":"Обновить",
"Hujjat saqlandi":"Документ сохранён","Hujjat yangilandi":"Документ обновлён","Yozuv yangilandi":"Запись обновлена","Yangilandi":"Обновлено",
"Boshlang'ich qoldiq yangilandi":"Начальный остаток обновлён","Band emas":"Не занято","Kamomad (Spisaniya)":"Недостача (списание)",
"login va parol":"логин и пароль","mahsulotlar":"продукты","Rezervuarlar ro'yxati":"Список резервуаров","yozing yoki tanlang":"введите или выберите",
"Me'yoriy yo'qotish":"Нормативные потери","Me'yoriy yo'qotish, kg":"Нормативные потери, кг","Yo'nalishlar":"Направления",
"Tizim bo'ylab tanlov ro'yxatlari uchun asosiy manba":"Основной источник списков выбора по всей системе",
"Tizimga kirish uchun login va parollarni shu yerdan boshqarasiz":"Здесь настраиваются логины и пароли для входа в систему",
"Yopilgan smenalarni foydalanuvchi uchun qayta tahrirlashga ruxsat berish":"Разрешить пользователю повторное редактирование закрытых смен",
"Nomenklatura ro'yxati shu neftbaza bo'yicha ko'rsatiladi":"Список номенклатуры отображается по выбранной нефтебазе",
"Rezervuarlar holati va tushirib olinmagan mahsulotlar shu neftbaza bo'yicha birga ko'rsatiladi":"Состояние резервуаров и неразгруженные продукты отображаются вместе по выбранной нефтебазе",
"Rezervuarlarga tushirib olinmagan yoki vagonlarga ortilib chiqarilmay qolgan mahsulotlar ko'rsatiladi":"Отображаются продукты, не слитые в резервуары или не отгруженные в вагоны",
"Avval Neftbazani tanlang, so'ng ma'lumotlarni kiriting":"Сначала выберите нефтебазу, затем введите данные",
"Barcha hujjat turlaridan tanlangan smena/sana bo'yicha yig'ma jurnal":"Сводный журнал по всем типам документов за выбранную смену/дату",
"Ortiqcha va kamomad yozuvlari birlashtirilgan ko'rinishda":"Записи излишков и недостач в объединённом виде",
"Filtrlarni tanlab, \"Hisobotni ko'rsatish\" tugmasini bosing":"Выберите фильтры и нажмите «Показать отчёт»",
"Σ Nomenklatura bo'yicha sof farq":"Σ Чистая разница по номенклатуре","Jami":"Итого","ta harakat ·":"движений ·","Sana ↑":"Дата ↑",
"Mahsulot":"Продукт","Komponent":"Компонент","Avto (kirim)":"Авто (приход)","Vagon (kirim)":"Вагон (приход)","Ishlab chiqarish (kirim)":"Производство (приход)",
"Avto (chiqim)":"Авто (расход)","Vagon (chiqim)":"Вагон (расход)","Ishlab chiqarish (chiqim)":"Производство (расход)",
// forma maydonlari
"Amaliyot sanasi":"Дата операции","Smena raqami":"Номер смены","Hujjat raqami":"Номер документа","Order raqami":"Номер ордера",
"Ishlab chiqarish hisobot №":"Производственный отчёт №","Joylashuv va nomenklatura":"Размещение и номенклатура","Yo'nalish va nomenklatura":"Направление и номенклатура",
"Rezervuar":"Резервуар","Rezervuar №":"Резервуар №","Rezervuar hajmi":"Объём резервуара","Qurilma":"Установка","Qurilma nomi":"Наименование установки",
"Sabab turi":"Тип причины","Boshqa":"Другое","Buzilish / sifatsizlik":"Порча / некондиция","Topshirilgan":"Сдано",
"Yuk holati":"Состояние груза","Yo'lda":"В пути","Yetib kelgan":"Прибыл","Yetib kelgan sana":"Дата прибытия","Yo'lga chiqqan sana":"Дата отправления",
"Jo'natilgan sana":"Дата отправки","Jo'natish joyi":"Пункт отправления","Yetkazib beruvchi":"Поставщик","Qabul qiluvchi (kontragent)":"Получатель (контрагент)",
"Yo'nalish (manzil)":"Направление (адрес)","Viloyat":"Область","Haydovchi":"Водитель","Avtomobil raqami":"Номер автомобиля","Avto №":"Авто №",
"TTN raqami":"Номер ТТН","TTN sanasi":"Дата ТТН","TTN №":"ТТН №","Nakladnoy raqami":"Номер накладной","Nakladnoy sanasi":"Дата накладной",
"Vagon raqami":"Номер вагона","Vagon №":"Вагон №","Vagon Tipi":"Тип вагона","Vagon parametrlari":"Параметры вагона","Tonnaj":"Тоннаж","Tara, kg":"Тара, кг",
"Balandlik, mm":"Высота налива, мм","Harorat, °C":"Температура, °C","Zichlik, kg/l":"Плотность, кг/л","Miqdor, litr":"Количество, л",
"Hujjat (nakladnoy) bo'yicha":"По документу (накладной)","Fakt bo'yicha":"По факту","Fakt bo'yicha (o'lchov)":"По факту (замер)","Fakt bo'yicha (o'lchov natijasi)":"По факту (результат замера)",
"Hujjat, kg":"По документу, кг","Fakt, kg":"Факт, кг","Farq, kg":"Разница, кг","Chegara, %":"Предел, %","Kamomad(-)/Ortiqcha(+), kg":"Недостача(-)/Излишки(+), кг",
"Fakt netto, kg":"Нетто факт, кг","Nakladnoy netto, kg":"Нетто по накладной, кг","Nakladnoy bo'yicha netto, kg":"Нетто по накладной, кг",
"Netto vazn, kg":"Вес нетто, кг","Netto vazn (fakt), kg":"Вес нетто (факт), кг","To'ldirilgan sana/vaqt":"Дата/время заполнения",
"kg/l":"кг/л","Litr":"Литр","litr":"литр","Liter":"Литр",
// ma'lumotnoma: rezervuar kalibrovkasi va boshqa bo'limlar
"Umumiy sath, sm":"Общий уровень, см","Umumiy hajm, litr":"Общий объём, л","Mahsulot osti suvi, litr":"Подтоварная вода, л","Mahsulot osti suvi, sm":"Подтоварная вода, см",
"Mahsulot zichligi":"Плотность продукта","Sof og'irligi, kg":"Масса нетто, кг","Mahsulot nomi":"Наименование продукта",
"Avto raqami":"Номер автомобиля","Pritsep raqami":"Номер прицепа","Haydovchi F.I.Sh.":"Ф.И.О. водителя","Kontragent nomi":"Наименование контрагента",
"Tashkilot nomi":"Наименование организации","Tashkilot STIR (INN)":"ИНН организации","Viloyat nomi":"Название области","Yo'nalish / manzil nomi":"Направление / адрес",
"Me'yor, %":"Норма, %","Neftbaza nomi (masalan, Zirabod)":"Название нефтебазы (например, Zirabod)",
"· Smena:":"· Смена:"
};
const CR = {"BOSH SAHIFA":"ГЛАВНАЯ","KIRIM":"ПРИХОД","CHIQIM":"РАСХОД","KIRIM-CHIQIM":"ПРИХОД-РАСХОД","AVTOTRANSPORT":"АВТОТРАНСПОРТ","VAGON":"ВАГОН","ISHLAB CHIQARISH":"ПРОИЗВОДСТВО",
"ZAVODDAN":"С ЗАВОДА","ZAVODGA":"НА ЗАВОД","ORTIQCHA":"ИЗЛИШКИ","KAMOMAD (SPISANIYA)":"НЕДОСТАЧА (СПИСАНИЕ)","OMBOR TAFOVUTI":"СКЛАДСКАЯ РАЗНИЦА","HISOBOTLAR":"ОТЧЁТЫ",
"MODDIY HISOBOT":"МАТЕРИАЛЬНЫЙ ОТЧЁТ","SMENA":"СМЕНА","REALIZATSIYA":"РЕАЛИЗАЦИЯ","SPRAVOCHNIKLAR":"СПРАВОЧНИКИ","ADMINISTRATOR":"АДМИНИСТРАТОР"};
// ===== T5: qo'shimcha interfeys iboralari =====
Object.assign(D, {
"Tilni almashtirish":"Сменить язык","Arxiv":"Архив","Arxivda":"В архиве","Arxivga olish":"Архивировать",
"Arxivga olingan yozuvlar. Tiklangan yozuv avvalgi raqami va barcha bog'lanishlari bilan qaytadi.":"Архивные записи. Восстановленная запись возвращается с прежним номером и всеми связями.",
"Barcha turlar":"Все типы","Turi":"Тип","Nomi":"Название","Tafsilot":"Подробности","Oxirgi o'zgarish":"Последнее изменение",
"Qidiruv":"Поиск","Nomi, kodi, neftbaza…":"Название, код, нефтебаза…","Yangilash":"Обновить","Tiklash":"Восстановить","Jami:":"Итого:",
"Ro'yxat qiymatlari":"Значения списков","Ro'yxat qiymati":"Значение списка","Kontragent":"Контрагент","Foydalanuvchi":"Пользователь",
"Foydalanuvchilar":"Пользователи","Neftbazalar":"Нефтебазы","Kontragentlar":"Контрагенты","Rezervuarlar":"Резервуары",
"Rezervuarga biriktirilgan mahsulot":"Продукт, закреплённый за резервуаром","Smenangiz bazasi":"База вашей смены",
"Sof hajmi, litr":"Объём нетто, л","Rezervuar sig'imi, litr (yoki V-1000)":"Ёмкость резервуара, л (или V-1000)",
"Neftbaza nomi (masalan, Zirabod)":"Название нефтебазы (например, Зирабад)",
"Administrator — eski parolni kiriting":"Администратор — введите старый пароль",
"Yangi parolni takrorlang":"Повторите новый пароль","Yangi parol (kamida 8 belgi)":"Новый пароль (не менее 8 символов)",
"Parol (kamida 8 belgi)":"Пароль (не менее 8 символов)","Joriy parol":"Текущий пароль",
"O'z parolimni o'zgartirish":"Изменить мой пароль","Kirish parolini tiklash":"Сбросить пароль входа",
"Smena parolini tiklash":"Сбросить пароль смены","Smena paroli":"Пароль смены","Shaxsiy parol (5 raqam)":"Личный пароль (5 цифр)",
"Rol":"Роль","Operator":"Оператор","Mehmon (faqat ko'rish)":"Гость (только просмотр)",
"faqat lotin harfi va raqam":"только латинские буквы и цифры","bo'sh qoldirsangiz tizim yaratadi":"если оставить пустым, система создаст",
"Biriktirilgan neftbazalar — bir nechtasini tanlash mumkin (Ctrl bilan)":"Закреплённые нефтебазы — можно выбрать несколько (с Ctrl)",
"Parollar shifrlangan holda saqlanadi va ko'rsatilmaydi. \"Parol\" tugmasi yangi parol yaratadi va uni bir marta ekranda ko'rsatadi.":"Пароли хранятся в зашифрованном виде и не отображаются. Кнопка «Пароль» создаёт новый пароль и показывает его на экране один раз.",
"Tugallanmagan hujjatlar":"Незавершённые документы","Hujjat":"Документ","Holat":"Статус","Ochish":"Открыть","O'zgartirish":"Изменить",
"Tasdiq kutmoqda":"Ожидает утверждения","Tasdiq kutmoqda:":"Ожидает утверждения:","· Tasdiq kutmoqda:":"· Ожидает утверждения:",
"O'tkazma":"Провести","O'tkazma kutmoqda":"Ожидает проводки","O'tkazma kutmoqda:":"Ожидает проводки:",
"Rad etish":"Отклонить","Rad etildi":"Отклонён","Yuk yo'lda":"Груз в пути","Administrator qarori kerak":"Требуется решение администратора",
"Yetib kelgach, faktni kiritib o'tkazma qiling":"После прибытия введите факт и проведите",
"Tuzatib, qayta o'tkazma qiling yoki bekor qiling":"Исправьте и проведите снова или отмените",
"Tekshirib, o'tkazma qiling":"Проверьте и проведите",
"· Tasdiq kutayotgan hujjatlar bo'yicha qaror qiling.":"· Примите решение по документам, ожидающим утверждения.",
"· Smena yopilishi uchun har biri o'tkazma qilinishi yoki bekor qilinishi kerak.":"· Чтобы закрыть смену, каждый из них нужно провести или отменить.",
"Tasdiq kutayotgan hujjatlar bo'yicha qaror qiling.":"Примите решение по документам, ожидающим утверждения.",
"Smena yopilishi uchun har biri o'tkazma qilinishi yoki bekor qilinishi kerak.":"Чтобы закрыть смену, каждый из них нужно провести или отменить.",
"Smena —":"Смена —","(umumiy — barcha bazalar)":"(общая — все базы)","umumiy":"общая","avto":"авто",
"Avto kirim":"Авто приход","Avto chiqim":"Авто расход","Vagon kirim":"Вагон приход","Vagon chiqim":"Вагон расход",
"Qurilmadan":"С установки","Qurilmaga":"На установку",
// holat, tur va o'lchov nomlari (server xabarlari ichida keladi)
"qoralama":"черновик","tasdiq kutmoqda":"ожидает утверждения","o'tkazma qilingan":"проведён","bekor qilingan":"отменён",
"faol":"активен","ta'mirda":"на ремонте","hisobdan chiqarilgan":"списан",
"yetkazib beruvchi":"поставщик","xaridor":"покупатель","tashuvchi":"перевозчик","aralash":"смешанный",
"avtomobil":"автомобиль","pritsep":"прицеп","haydovchi":"водитель","yo'nalish":"направление","viloyat":"область",
"qurilma":"установка","tashkilot":"организация","Kg":"Кг","Zichlik":"Плотность","Bu me'yor":"Эта норма",
"Saqlashda xato":"Ошибка при сохранении","Serverdan o'qib bo'lmadi":"Не удалось получить данные с сервера",
"Saqlashda xato:":"Ошибка при сохранении:","Serverdan o'qib bo'lmadi:":"Не удалось получить данные с сервера:",
"Administrator":"Администратор",
// holatga bog'liq yozuvlar (faqat ma'lum vaziyatda ko'rinadi)
"Muallif yoki administrator hal qiladi":"Решает автор или администратор",
"Smena egasi yoki administrator":"Владелец смены или администратор",
"Rezervuarga mahsulot biriktirilmagan":"К резервуару не привязан продукт",
"Yuklanmoqda…":"Загрузка…","Login:":"Логин:","Parol:":"Пароль:","Smena paroli:":"Пароль смены:",
"Yozib oldim":"Я записал(а)",
"Demo rejimi: login admin, parol admin123":"Демо-режим: логин admin, пароль admin123","Demo rejimi: login user, parol user123":"Демо-режим: логин user, пароль user123",
"Bu ma'lumot faqat hozir ko'rsatiladi. Yozib oling va foydalanuvchiga yetkazing — keyin uni ko'rish imkoni bo'lmaydi, faqat qaytadan tiklash mumkin.":"Эти данные показываются только сейчас. Запишите их и передайте пользователю — потом посмотреть их будет нельзя, можно только сбросить заново."
});
const DN = {}; for(const k in D) DN[N(k)] = D[k];
// Dinamik matnlar uchun andozalar
const P = [
 [/^Faol smena — (\d+)-Smena$/, "Активная смена — смена №$1"],
 [/^Siz hozir (\d+)-Smenada ishlayapsiz$/, "Вы сейчас работаете в смене №$1"],
 [/^(\d+)-Smena orqali ma'lumot kiritishingiz mumkin \(quyida\)$/, "Можно вводить данные через смену №$1 (ниже)"],
 [/^(.+) neftbazasi bo'yicha real vaqt hisob-kitobi( \(kirim − chiqim\))?$/, (m,a,b)=>"Расчёт в реальном времени по нефтебазе "+a+(b?" (приход − расход)":"")],
 [/^(\d+)-Smena$/i, "Смена №$1"],
 [/^Smena (\d+)$/i, "Смена $1"],
 [/^(\d+)-Smena ochildi$/, "Смена №$1 открыта"],
 [/^(\d+)-Smena yopildi$/, "Смена №$1 закрыта"],
 [/^(\d+)-Smenaga kirdingiz — ma'lumot kiritishni davom ettirishingiz mumkin$/, "Вы вошли в смену №$1 — можно продолжить ввод данных"],
 [/^(\d+)-Smena (\d+) daqiqaga tahrirlashga ochildi$/, "Смена №$1 открыта для редактирования на $2 мин"],
 [/^Nom yangilandi · (\d+) ta yozuvda almashtirildi$/, "Наименование обновлено · заменено записей: $1"],
 [/^Rezervuar sig'imi yetarli emas! Bo'sh joy: (.+?) l \(sig'im: (.+?) l(?:, hozirgi qoldiq: (.+?) l)?\)$/,
   (m,a,b,c)=>"Недостаточно ёмкости резервуара! Свободно: "+a+" л (ёмкость: "+b+" л"+(c?", текущий остаток: "+c+" л":"")+")"],
 [/^Manba varaq: (.+)$/, "Исходный лист: $1"],
 [/^To'ldiring: (.+)$/, (m,a)=>"Заполните: "+a.split(', ').map(x=>DN[x]||x).join(', ')],
 [/^(.+) neftbazasi rezervuarlari$/, "Резервуары нефтебазы $1"],
 [/^Harakatlar tarixi — (.*)$/, "История движений — $1"],
];
const S = [
 [/(\d+)-Smena/g,"смена №$1"],[/Mas'ul:/g,"Ответственный:"],[/Ochilgan:/g,"Открыта:"],[/Yopilgan:/g,"Закрыта:"],[/Jami kirim:/g,"Итого приход:"],[/Jami chiqim:/g,"Итого расход:"],
 [/\byopilgan\b/g,"закрыта"],[/Ochiq ·/g,"Открыта ·"],[/(\d+) soat/g,"$1 ч"],[/(\d+) daqiqa/g,"$1 мин"],[/ qoldi\b/g," осталось"],[/(\d) kg\b/g,"$1 кг"],[/(\d) ta hujjat/g,"$1 док."],
 [/(\d) l\b/g,"$1 л"],
  [/, qoralama\)/g,", черновик)"],[/, tasdiq kutmoqda\)/g,", ожидает утверждения)"],[/ va yana (\d+) ta$/,", и ещё $1"],[/\bKirim:/g,"Приход:"],[/\bChiqim:/g,"Расход:"],[/· Smena:/g,"· Смена:"],[/\bDavr:/g,"Период:"]
];
// ===== T5: shablonlar — server va interfeys xabarlari =====
// O'zbekcha shablonda {} — o'zgaruvchi qism (nom, raqam, kod); ruscha
// tarjimada {1}, {2} ... — o'sha qismlar tartib raqami bilan. Qism lug'atda
// bo'lsa (masalan, holat nomi "qoralama") — u ham tarjima qilinadi.
// Serverga yangi xabar qo'shilsa — shu ro'yxatga ham qo'shing
// (tests/test_i18n.py tarjimasizini topadi).
const T = [
// --- smena
['"{}" bazasida {}-smena allaqachon ochiq ({}). Avval uni yoping','На базе "{1}" уже открыта смена №{2} ({3}). Сначала закройте её'],
['"{}" bazasida ochiq smena yo\'q ({} rezervuari shu bazada). Avval o\'sha bazada smenani oching','На базе "{1}" нет открытой смены (резервуар {2} находится на этой базе). Сначала откройте смену на этой базе'],
['{}-smena boshqa bazaga tegishli, {} rezervuari esa o\'z bazasining smenasiga yoziladi','Смена №{1} относится к другой базе, а резервуар {2} записывается в смену своей базы'],
['{}-smena ochiq — ruxsat berish shart emas','Смена №{1} открыта — разрешение не требуется'],
['{}-smena ochiq — uni "Smenani yopish" bilan yoping','Смена №{1} открыта — закройте её кнопкой «Закрыть смену»'],
['{}-smena topilmadi','Смена №{1} не найдена'],
['{}-smena yopilgan va ruxsat muddati tugagan. Administrator smenani qayta ochib berishi kerak','Смена №{1} закрыта, срок разрешения истёк. Администратор должен снова открыть смену'],
['Neftbazada ochiq smena yo\'q','На нефтебазе нет открытой смены'],
['Sizda "{}" bazasida {}-smena ochiq. Yangi smena ochishdan oldin uni yoping','У вас открыта смена №{2} на базе "{1}". Закройте её перед открытием новой'],
['Sizda ochiq smena yo\'q. Avval smenani oching','У вас нет открытой смены. Сначала откройте смену'],
['Sizda ochiq smena yo\'q. Spravochnikka yozish uchun avval smenani oching','У вас нет открытой смены. Чтобы вносить данные в справочник, сначала откройте смену'],
['Sizga shaxsiy (smena) parol berilmagan. Administratorga murojaat qiling','Вам не выдан личный пароль смены. Обратитесь к администратору'],
['Smena ochish uchun shaxsiy parolni kiriting','Для открытия смены введите личный пароль'],
['Smenada {} ta tugallanmagan hujjat bor: {}. Ularni o\'tkazma qiling yoki bekor qiling, so\'ng smenani yoping','В смене незавершённых документов: {1} — {2}. Проведите или отмените их, затем закройте смену'],
['{}-smenani {} ochgan. Boshqa foydalanuvchining ochiq smenasiga hujjat kiritib bo\'lmaydi — hujjatni smena egasi kiritadi yoki smena yopilgach o\'z smenangizni oching','Смену №{1} открыл(а) {2}. В открытую смену другого пользователя нельзя вводить документы — документ вводит владелец смены, либо после закрытия смены откройте свою'],
['Shaxsiy parol {} marta noto\'g\'ri kiritildi. {} daqiqadan keyin qayta urinib ko\'ring yoki administratorga murojaat qiling','Личный пароль введён неверно {1} раз(а). Повторите через {2} мин или обратитесь к администратору'],
['Shaxsiy parol aniq {} ta raqamdan iborat bo\'lishi kerak','Личный пароль должен состоять ровно из {1} цифр'],
['Smena {} yopilgan — o\'tkazma taqiqlangan. Administrator smenani vaqtincha ochib berishi kerak','Смена {1} закрыта — проводка запрещена. Администратор должен временно открыть смену'],
['Smena {} yopilgan — o\'tkazma taqiqlangan','Смена {1} закрыта — проводка запрещена'],
['{}-Smena ochildi — {}','Смена №{1} открыта — {2}'],
['{}-Smenaga kirdingiz ({}) — unutilgan hujjatni kiritishingiz mumkin','Вы вошли в смену №{1} ({2}) — можно ввести забытый документ'],
// --- hujjatlar
['{} hujjati "{}" holatida va tahrirlanmaydi. Faqat qoralama yoki tasdiq kutayotgan hujjat tahrirlanadi','Документ {1} в статусе "{2}" и не редактируется. Редактировать можно только черновик или документ, ожидающий утверждения'],
['{} hujjati "{}" holatida. Faqat qoralama hujjatni bekor qilish mumkin','Документ {1} в статусе "{2}". Отменить можно только черновик'],
['{} hujjati "{}" holatida. Faqat qoralama hujjatni o\'tkazma qilish mumkin','Документ {1} в статусе "{2}". Провести можно только черновик'],
['{} hujjati "{}" holatida. Qaror faqat tasdiq kutayotgan hujjat uchun qabul qilinadi','Документ {1} в статусе "{2}". Решение принимается только по документу, ожидающему утверждения'],
['{} hujjati administrator tasdig\'ini kutmoqda — qarorni administrator qabul qiladi','Документ {1} ожидает утверждения администратора — решение принимает администратор'],
['{} hujjatida qator yo\'q','В документе {1} нет строки'],
['{} hujjatida qatorlar yo\'q','В документе {1} нет строк'],
['{} hujjatida yuk holati "yo\'lda". Mahsulot yetib kelgach, fakt ko\'rsatkichlarini kiritib, keyin o\'tkazma qiling','В документе {1} груз в пути. После прибытия продукта введите фактические показатели, затем проведите документ'],
['{} hujjatining smenasi yopilgan — hujjat qulflangan. O\'zgartirish uchun administratorga murojaat qiling','Смена документа {1} закрыта — документ заблокирован. Для изменения обратитесь к администратору'],
['{} raqamli hujjat topilmadi','Документ №{1} не найден'],
['Bekor qilish sababini yozing (kamida 5 belgi)','Укажите причину отмены (не менее 5 символов)'],
['Qaror sababini yozing (kamida 5 belgi)','Укажите причину решения (не менее 5 символов)'],
['Bu hujjat boshqa neftbazaga tegishli','Этот документ относится к другой нефтебазе'],
['Hujjat sanasi {} — bugundan {} kundan ko\'proq orqada','Дата документа {1} — более чем на {2} дн. раньше сегодняшней'],
['Hujjatni faqat muallifi yoki administrator tahrirlaydi','Документ редактирует только его автор или администратор'],
['Hujjatni faqat uning muallifi o\'tkazma qila oladi','Провести документ может только его автор'],
['Hujjatni faqat uning muallifi yoki administrator bekor qila oladi','Отменить документ может только его автор или администратор'],
['Hujjatning ba\'zi qatorlarida hisoblangan hajm yoki massa yo\'q','В некоторых строках документа нет рассчитанного объёма или массы'],
['Majburiy maydonlar to\'ldirilmagan: {}','Не заполнены обязательные поля: {1}'],
['{} uchun mos kelmaydigan maydonlar: {}','Неподходящие поля для {1}: {2}'],
['Qoldiqqa yoziladigan miqdor aniqlanmadi: kg yoki litr va zichlikni kiriting','Не определено количество для записи в остаток: введите кг или литры и плотность'],
['Fakt miqdori nol, nakladnoyda esa miqdor ko\'rsatilgan','Фактическое количество равно нулю, а в накладной количество указано'],
['Farq {} kg — me\'yor chegarasidan {} barobar ko\'p ({} kg dan ortiq)','Разница {1} кг — в {2} раза больше предела нормы (более {3} кг)'],
['Farq nakladnoyning {}% ini tashkil qiladi — ruxsat etilgan {}% dan ortiq','Разница составляет {1}% от накладной — больше допустимых {2}%'],
['Zichlik farqi {} kg/l — ruxsat etilgan {} kg/l dan ortiq (nakladnoy {}, fakt {})','Разница плотности {1} кг/л — больше допустимых {2} кг/л (накладная {3}, факт {4})'],
['{} me\'yordan oshdi: {} kg (chegara {} kg, me\'yor {}%). Dalolatnoma tuzilishi kerak','{1} превышает норму: {2} кг (предел {3} кг, норма {4}%). Необходимо составить акт'],
['"{}" uchun me\'yoriy yo\'qotish belgilanmagan — 0% olindi. Spravochnikda me\'yorni kiriting','Для "{1}" норма потерь не задана — принято 0%. Укажите норму в справочнике'],
['Tizim operatsiyani shubhali deb topdi. O\'tkazma uchun administrator tasdig\'i kerak','Система сочла операцию подозрительной. Для проводки требуется утверждение администратора'],
['Bunday raqamli hujjat shu neftbazada allaqachon mavjud','Документ с таким номером на этой нефтебазе уже существует'],
// --- rezervuar, sig'im, o'lchov
['{} rezervuari "{}" holatida','Резервуар {1} в статусе "{2}"'],
['{} rezervuari boshqa bazada. Hujjatni boshqa bazaga ko\'chirib bo\'lmaydi — uni bekor qilib, yangisini kiriting','Резервуар {1} находится на другой базе. Документ нельзя перенести на другую базу — отмените его и введите новый'],
['{} rezervuari kirimdan keyin {}% ga to\'ladi — ruxsat etilgan {}% dan ortiq','После прихода резервуар {1} заполнится на {2}% — больше допустимых {3}%'],
['{} rezervuarida "{}" bor. Bu rezervuarga boshqa mahsulot kiritib bo\'lmaydi','В резервуаре {1} находится "{2}". Другой продукт в этот резервуар вводить нельзя'],
['{} rezervuarida {} kg bor, {} kg chiqim qilib bo\'lmaydi','В резервуаре {1} имеется {2} кг, расход {3} кг невозможен'],
['{} rezervuariga mahsulot biriktirilmagan. Avval Ma\'lumotnomalar - Rezervuarlar bo\'limida mahsulot biriktiring','К резервуару {1} не привязан продукт. Сначала привяжите продукт в разделе Справочники - Резервуары'],
['Rezervuarga mahsulot biriktirilmagan. Avval Ma\'lumotnomalar - Rezervuarlar bo\'limida mahsulot biriktiring','К резервуару не привязан продукт. Сначала привяжите продукт в разделе Справочники - Резервуары'],
['{} rezervuariga sig\'maydi: hozir {} l, kirim {} l, jami {} l — sig\'im {} l. Bo\'sh joy: {} l','Резервуар {1} не вмещает: сейчас {2} л, приход {3} л, итого {4} л — ёмкость {5} л. Свободно: {6} л'],
['{} rezervuarining mahsuloti "{}" arxivda. Avval mahsulotni tiklang','Продукт резервуара {1} ("{2}") в архиве. Сначала восстановите продукт'],
['{} raqamli rezervuar topilmadi','Резервуар №{1} не найден'],
['Rezervuar boshqa neftbazaga tegishli: {}','Резервуар относится к другой нефтебазе: {1}'],
['Rezervuar topilmadi: {}','Резервуар не найден: {1}'],
['Bu rezervuar boshqa neftbazaga tegishli','Этот резервуар относится к другой нефтебазе'],
['Shu bazada {} kodli faol rezervuar allaqachon bor','На этой базе уже есть активный резервуар с кодом {1}'],
['Bunday raqamli rezervuar shu neftbazada allaqachon mavjud','Резервуар с таким номером на этой нефтебазе уже существует'],
['Siz "{}" bazasida smenadasiz, {} rezervuari esa "{}" bazasida. Hujjat faqat smenangiz bazasida kiritiladi','Вы на смене на базе "{1}", а резервуар {2} — на базе "{3}". Документ вводится только на базе вашей смены'],
['{} manfiy bo\'lishi mumkin emas','{1}: значение не может быть отрицательным'],
['Bo\'sh rezervuarda (0 kg, 0 l) zichlikni hisoblab bo\'lmaydi — zichlikni kiriting','Для пустого резервуара (0 кг, 0 л) плотность вычислить нельзя — введите плотность'],
['Hisoblangan zichlik {} kg/l — bunday bo\'lmaydi. Kg va litrni tekshiring','Рассчитанная плотность {1} кг/л — такого не бывает. Проверьте кг и литры'],
['Kg va litrdan biri 0, ikkinchisi emas — ular bir-biriga mos emas. Bo\'sh rezervuar uchun ikkalasini ham 0 kiriting','Одно из значений (кг или литры) равно 0, а другое нет — они не согласуются. Для пустого резервуара введите 0 в оба поля'],
['Kg, litr va zichlik bir-biriga mos emas: {} l × {} = {} kg, kiritilgan {} kg (farq {}%). Ruxsat etilgan farq — {}%','Кг, литры и плотность не согласуются: {1} л × {2} = {3} кг, введено {4} кг (разница {5}%). Допустимая разница — {6}%'],
['Kg, litr va zichlikdan kamida ikkitasini kiriting','Введите минимум два значения из трёх: кг, литры, плотность'],
['Zichlik 0 dan katta va 10 dan kichik bo\'lishi kerak (kg/l)','Плотность должна быть больше 0 и меньше 10 (кг/л)'],
// --- kalibrovka fayli
['{} mm da hajm kamayib ketdi ({} -> {}). Sath oshganda hajm kamaymasligi kerak','На уровне {1} мм объём уменьшился ({2} -> {3}). С ростом уровня объём не должен уменьшаться'],
['{} mm sathi ikki marta kiritilgan','Уровень {1} мм указан дважды'],
['{}-qatorda manfiy qiymat','Отрицательное значение в строке {1}'],
['{}-qatorni o\'qib bo\'lmadi: {}','Не удалось прочитать строку {1}: {2}'],
['Fayl juda katta (2 MB dan oshmasin)','Файл слишком большой (не более 2 МБ)'],
['Fayl kodlashini o\'qib bo\'lmadi (UTF-8 yoki Windows-1251 kerak)','Не удалось определить кодировку файла (нужна UTF-8 или Windows-1251)'],
['Faylda kamida ikkita qator bo\'lishi kerak (ustunlar: level_mm; volume_l)','В файле должно быть не менее двух строк (столбцы: level_mm; volume_l)'],
['Jadval juda katta: {} qator (ruxsat etilgani {})','Таблица слишком большая: {1} строк (допустимо {2})'],
['Bu sath jadvalning shu versiyasida allaqachon bor','Этот уровень уже есть в данной версии таблицы'],
// --- spravochnik va huquqlar
['"{}" mahsuloti "{}" bazasining nomenklaturasida. Bu bazaga faqat o\'z yoki umumiy nomenklatura biriktiriladi','Продукт "{1}" входит в номенклатуру базы "{2}". К этой базе можно привязать только её собственную или общую номенклатуру'],
['{} "{}" bazasiga tegishli. Siz faqat "{}" bazasida ishlaysiz','{1} относится к базе "{2}". Вы работаете только на базе "{3}"'],
['Siz faqat "{}" bazasi spravochnigiga yoza olasiz (ochiq smenangiz shu bazada)','Вы можете вносить данные только в справочник базы "{1}" (ваша открытая смена на этой базе)'],
['Spravochnikni o\'zgartirish huquqingiz yo\'q','У вас нет прав на изменение справочника'],
['Arxivdagi yozuvni faqat administrator tiklaydi','Архивную запись восстанавливает только администратор'],
['Bu me\'yor boshqa neftbazaga tegishli','Эта норма относится к другой нефтебазе'],
['{} raqamli me\'yor topilmadi','Норма №{1} не найдена'],
['{} raqamli mahsulot topilmadi','Продукт №{1} не найден'],
['{} raqamli kontragent topilmadi','Контрагент №{1} не найден'],
['{} raqamli neftbaza topilmadi','Нефтебаза №{1} не найдена'],
['{} raqamli yozuv topilmadi','Запись №{1} не найдена'],
['{} raqamli foydalanuvchi topilmadi','Пользователь №{1} не найден'],
['Neftbaza topilmadi: {}','Нефтебаза не найдена: {1}'],
['STIR {} faol kontragentda band: "{}"','ИНН {1} уже занят активным контрагентом: "{2}"'],
['{} bazasida {} ta faol rezervuar bor. Avval ularni arxivga oling','На базе {1} есть активные резервуары: {2}. Сначала переведите их в архив'],
['Bunday 1C kodli mahsulot allaqachon mavjud','Продукт с таким кодом 1С уже существует'],
['Bunday 1C kodli kontragent allaqachon mavjud','Контрагент с таким кодом 1С уже существует'],
['Bunday kodli neftbaza allaqachon mavjud','Нефтебаза с таким кодом уже существует'],
['Neftbazada ochiq smena allaqachon bor','На нефтебазе уже есть открытая смена'],
['Bu mahsulot uchun me\'yor allaqachon belgilangan','Для этого продукта норма уже задана'],
['Bunday qiymat ro\'yxatda allaqachon bor','Такое значение в списке уже есть'],
['Bunday yozuv allaqachon mavjud','Такая запись уже существует'],
['Siz bir nechta neftbazada ishlaysiz — qaysi biri ekanini ko\'rsating','Вы работаете на нескольких нефтебазах — укажите, на какой'],
['Siz boshqa neftbaza bilan ishlay olmaysiz','Вы не можете работать с другой нефтебазой'],
['depot_id ko\'rsating: bazada bir nechta neftbaza bor','Укажите depot_id: в базе несколько нефтебаз'],
['kind quyidagilardan biri bo\'lishi kerak: {}','kind должен быть одним из: {1}'],
['kind quyidagilardan biri: {}','kind — одно из значений: {1}'],
['status quyidagilardan biri: {}','status — одно из значений: {1}'],
['date_from date_to dan katta bo\'lmasligi kerak','date_from не должна быть больше date_to'],
['{} jadvali faqat qo\'shish uchun (append-only): {} taqiqlangan','Таблица {1} только для добавления (append-only): {2} запрещено'],
// --- arxiv (T1)
['"{}" nomli faol kontragent allaqachon bor','Активный контрагент с названием "{1}" уже существует'],
['"{}" nomli faol neftbaza allaqachon bor','Активная нефтебаза с названием "{1}" уже существует'],
['"{}" nomli faol nomenklatura shu bazada allaqachon bor — ikki xil yozuv chalkashlik keltiradi','Активная номенклатура "{1}" на этой базе уже существует — две одинаковые записи приведут к путанице'],
['"{}" qiymati ro\'yxatda allaqachon faol','Значение "{1}" в списке уже активно'],
['{} "{}" neftbazasiga tegishli, u esa arxivda. Avval neftbazani tiklang','{1} относится к нефтебазе "{2}", а она в архиве. Сначала восстановите нефтебазу'],
['{} arxivda emas — tiklash kerak emas','{1}: запись не в архиве — восстанавливать не нужно'],
['{}: {} raqamli yozuv topilmadi','{1}: запись №{2} не найдена'],
['Me\'yor mahsuloti "{}" arxivda. Avval mahsulotni tiklang','Продукт нормы "{1}" в архиве. Сначала восстановите продукт'],
['Foydalanuvchi arxivdagi neftbazaga biriktirilgan: {}. Avval bazani tiklang yoki foydalanuvchining bazalarini o\'zgartiring','Пользователь привязан к нефтебазе в архиве: {1}. Сначала восстановите базу или измените базы пользователя'],
['Noma\'lum tur: {}. Mumkin: {}','Неизвестный тип: {1}. Допустимо: {2}'],
// --- foydalanuvchi va kirish
['"{}" roli bazada topilmadi','Роль "{1}" не найдена в базе данных'],
['Noma\'lum rol: {}. Mumkin: {}','Неизвестная роль: {1}. Допустимо: {2}'],
['Avtorizatsiya talab qilinadi','Требуется авторизация'],
['Bu amal faqat administrator uchun','Это действие доступно только администратору'],
['Mehmon rolida ma\'lumot o\'zgartirib bo\'lmaydi','В роли гостя данные изменять нельзя'],
['Bu tizimdagi yagona administrator — arxivga olib bo\'lmaydi','Это единственный администратор в системе — его нельзя архивировать'],
['Bu tizimdagi yagona administrator — rolini o\'zgartirib bo\'lmaydi','Это единственный администратор в системе — его роль нельзя изменить'],
['Eski parol noto\'g\'ri','Старый пароль неверен'],
['Login yoki parol noto\'g\'ri','Неверный логин или пароль'],
['Yangi parol eskisidan farq qilishi kerak','Новый пароль должен отличаться от старого'],
['Bunday login allaqachon mavjud','Такой логин уже существует'],
['Server xatosi ({})','Ошибка сервера ({1})'],
// --- adapter yorliqlari ("yorliq: xabar" ko'rinishidagi eslatmalar)
['"{}" o\'lchovi','Замер "{1}"'],
['"{}" rezervuari','Резервуар "{1}"'],
['"{}" kontragenti','Контрагент "{1}"'],
['"{}" neftbazasi','Нефтебаза "{1}"'],
['"{}" nomenklaturasi','Номенклатура "{1}"'],
['"{}" mahsuloti','Продукт "{1}"'],
['Me\'yor "{}"','Норма "{1}"'],
['{} rezervuari','Резервуар {1}'],
// --- interfeys xabarlari (toast, tasdiq oynasi)
['"{}" STIRi 9 ta raqamdan iborat bo\'lishi kerak — saqlanmadi','ИНН "{1}" должен состоять из 9 цифр — не сохранено'],
['"{}" arxivga olindi','"{1}" перемещён в архив'],
['"{}" arxivga olindi — eski hujjatlarda saqlanib qoladi','"{1}" перемещён в архив — в старых документах сохраняется'],
['"{}" arxivga olinmadi: {}','"{1}" не перемещён в архив: {2}'],
['"{}" foydalanuvchisini arxivga olasizmi? U tizimga kira olmaydi, lekin uning nomi eski hujjatlarda qoladi.','Переместить пользователя "{1}" в архив? Он не сможет войти в систему, но его имя останется в старых документах.'],
['"{}" qo\'shildi — zichlik {} deb olindi, kerak bo\'lsa o\'zgartiring','"{1}" добавлен — плотность принята {2}, при необходимости измените'],
['"{}" sig\'imi ko\'rsatilmagan','Для "{1}" не указана ёмкость'],
['"{}" tiklandi','"{1}" восстановлен'],
['"{}" uchun "{}" neftbazasi topilmadi','Для "{1}" не найдена нефтебаза "{2}"'],
['"{}" uchun me\'yorni ({}%) o\'chirmoqchimisiz? Eski hujjatlardagi foiz o\'zgarmaydi. Yangi hujjatlarda bu mahsulot uchun me\'yor 0% olinadi va o\'tkazmada ogohlantirish chiqadi. Yozuv arxivga o\'tadi, administrator uni tiklay oladi.','Удалить норму ({2}%) для "{1}"? Процент в старых документах не изменится. В новых документах для этого продукта будет принято 0%, и при проводке появится предупреждение. Запись переходит в архив, администратор может её восстановить.'],
['"{}": "{}" nomenklaturada topilmadi — mahsulot biriktirilmadi','"{1}": "{2}" не найден в номенклатуре — продукт не привязан'],
['{} "{}" arxivdan tiklansinmi? Yozuv avvalgi raqami va barcha bog\'lanishlari bilan qaytadi.','{1} "{2}": восстановить из архива? Запись вернётся с прежним номером и всеми связями.'],
['{} o\'tkazma qilindi','{1} проведён'],
['{} saqlandi','{1} сохранён'],
['{} — va yana {} ta xabar','{1} — и ещё сообщений: {2}'],
['{}: tizim shubhali deb topdi — administrator tasdig\'iga yuborildi.','{1}: система сочла операцию подозрительной — отправлено на утверждение администратору.'],
['Arxivga olindi','Перемещено в архив'],
['F.I.Sh va loginni to\'ldiring','Заполните Ф.И.О. и логин'],
['Hujjat administrator tasdig\'ini kutmoqda — uni administrator rad etadi','Документ ожидает утверждения администратора — отклонить его может администратор'],
['Hujjat bekor qilindi','Документ отменён'],
['Hujjat topilmadi — sahifani yangilang','Документ не найден — обновите страницу'],
['Ikkala parolni ham kiriting','Введите оба пароля'],
['Me\'yor 0 dan 100 gacha bo\'lishi kerak','Норма должна быть от 0 до 100'],
['Me\'yor uchun "{}" topilmadi','Для нормы не найдено: "{1}"'],
['Me\'yor yangilandi','Норма обновлена'],
['Neftbazani tanlang','Выберите нефтебазу'],
['O\'tkazma qilingan hujjat o\'chirilmaydi — u qoldiqqa yozilgan. Xato bo\'lsa, administratorga murojaat qiling','Проведённый документ нельзя удалить — он учтён в остатке. Если это ошибка, обратитесь к администратору'],
['Parol o\'zgartirildi','Пароль изменён'],
['Sabab juda qisqa','Причина слишком короткая'],
['Shaxsiy parol 5 ta raqamdan iborat','Личный пароль состоит из 5 цифр'],
['Yangi parol kamida 8 belgidan iborat bo\'lsin','Новый пароль должен содержать не менее 8 символов'],
['Yangi parollar bir xil emas','Новые пароли не совпадают'],
['Administrator: {}','Администратор: {1}'],
['sig\'imi {} l','ёмкость {1} л'],
['{} · {}','{1} · {2}'],
];
const reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const TC = T.map(([uz, ru]) => [new RegExp('^' + N(uz).split('{}').map(reEsc).join('(.+?)') + '$'), ru]);
let depth = 0;
function trPart(g){
  const t = N(g);
  if(DN[t]) return DN[t];
  if(t.includes(', ') && t.split(', ').some(x => DN[x])) return t.split(', ').map(x => DN[x] || x).join(', ');
  const r = depth < 3 ? tr(t) : null;
  return r == null ? g : r;
}
function trTemplate(t){
  for(const [re, ru] of TC){
    const m = t.match(re);
    if(m){ depth++; try { return ru.replace(/\{(\d)\}/g, (_, i) => trPart(m[+i])); } finally { depth--; } }
  }
  return null;
}

function tr(raw){
  const t = N(raw); if(!t || !/[A-Za-z]/.test(t)) return null;
  if(DN[t]) return DN[t];
  if(/^\+\s/.test(t)){ const r=DN[t.replace(/^\+\s*/,'')]; if(r) return '+ '+r; }
  if(t.includes(' / ') && t === t.toUpperCase()){ const p=t.split(' / '); if(p.every(x=>CR[x])) return p.map(x=>CR[x]).join(' / '); }
  if(CR[t]) return CR[t];
  for(const [re,r] of P){ if(re.test(t)) return t.replace(re,r); }
  // T5: "yorliq: xabar" — ikkala qism ham tarjima bo'lsa, qismlab (aks holda
  // shablon boshidagi {} yorliqni ham yutib yuborardi: "Резервуар Резервуар ...")
  const cj = t.indexOf(': ');
  if(cj > 0 && depth < 3){
    depth++;
    try {
      const a = N(t.slice(0, cj)), b = t.slice(cj + 2);
      // yorliq faqat aniq ibora yoki shablon bo'lsa (ro'yxat/qisman emas)
      const ra = DN[a] || trTemplate(a), rb = trPart(b);
      if(ra != null && ra !== a && rb !== b) return ra + ': ' + rb;
    } finally { depth--; }
  }
  // T5: server va interfeys xabarlari shablonlari
  const tm = trTemplate(t); if(tm!=null && tm!==t) return tm;
  // "yorliq: xabar" (adapter eslatmalari, "Saqlashda xato: ...") — qismlab
  const ci = t.indexOf(': ');
  if(ci > 0 && depth < 3){
    depth++;
    try {
      const a = t.slice(0, ci), b = t.slice(ci + 2);
      const ra = trPart(a), rb = trPart(b);
      if(ra !== a || rb !== b) return ra + ': ' + rb;
    } finally { depth--; }
  }
  if(t.includes(' — ')){ const p=t.split(' — '); if(p.some(x=>DN[x])) return p.map(x=>DN[x]||x).join(' — '); }
  let o=t; for(const [re,r] of S) o=o.replace(re,r);
  if(o!==t && /^[A-Z0-9]/.test(t)) o=o.charAt(0).toUpperCase()+o.slice(1);
  return o!==t ? o : null;
}
const ORIG = new WeakMap(), ATTRS=['placeholder','title'];
function doText(n){ const v=n.nodeValue; const r=tr(v); if(r==null) return;
  if(!ORIG.has(n)) ORIG.set(n,{t:v}); const m=v.match(/^\s*/)[0], e=v.match(/\s*$/)[0]; n.nodeValue=m+r+e; }
function doEl(el){ for(const a of ATTRS){ const v=el.getAttribute&&el.getAttribute(a); if(!v) continue; const r=tr(v); if(r==null) continue;
  const o=ORIG.get(el)||{}; if(!o[a]) { o[a]=v; ORIG.set(el,o); } el.setAttribute(a,r); } }
function walk(root){
  if(root.nodeType===3){ doText(root); return; }
  if(root.nodeType!==1 || /^(SCRIPT|STYLE|TEXTAREA)$/.test(root.tagName)) return;
  doEl(root);
  const w=document.createTreeWalker(root,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT,{acceptNode:n=>n.nodeType===1&&/^(SCRIPT|STYLE|TEXTAREA)$/.test(n.tagName)?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT});
  let n; while((n=w.nextNode())){ n.nodeType===3?doText(n):doEl(n); }
}
let busy=false;
const obs = new MutationObserver(ms=>{ if(window.APP_LANG!=='ru'||busy) return; busy=true;
  for(const m of ms){ if(m.type==='childList') m.addedNodes.forEach(walk); else if(m.type==='attributes') doEl(m.target); } busy=false; });
function restore(){ const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT|NodeFilter.SHOW_ELEMENT); let n;
  while((n=w.nextNode())){ const o=ORIG.get(n); if(!o) continue; if(n.nodeType===3) n.nodeValue=o.t; else for(const a of ATTRS) if(o[a]) n.setAttribute(a,o[a]); ORIG.delete(n); } }
function updBtn(){ ['langbtn','authLangBtn'].forEach(id=>{ const b=document.getElementById(id); if(b) b.textContent = window.APP_LANG==='ru' ? 'UZ' : 'RU'; }); }
window.nbTr = tr; /* eksport (CSV) sarlavhalari uchun */
window.setLang = function(l){
  window.APP_LANG = l; document.documentElement.lang = l;
  try{ localStorage.setItem('nb_lang', l); }catch(e){}
  if(l==='ru'){ walk(document.body); } else { restore(); }   /* qayta render qilinmaydi — formadagi saqlanmagan qiymatlar yo'qolmasin */
  updBtn();
};
window.toggleLang = () => setLang(window.APP_LANG==='ru' ? 'uz' : 'ru');
obs.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:ATTRS});
let saved='uz'; try{ saved = localStorage.getItem('nb_lang') || 'uz'; }catch(e){}
setLang(saved);
})();
