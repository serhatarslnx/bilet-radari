# Bilet Radarı

Belirlediğin tarih aralığında en uygun gidiş ve dönüş günlerini bulan, valizli fiyatları karşılaştıran ve fiyat düşünce haber veren kişisel bilet tarayıcısı. Ücretsiz çalışır: tarama GitHub Actions'ta, arayüz GitHub Pages'te durur. Telefonda ana ekrana eklenince uygulama gibi açılır.

## Ne yapar

- **Tarih penceresi:** "4–12 Mart arası, 6 gün" dersen pencereye sığan bütün gidiş günlerini dener. Örnekte bunlar 4, 5, 6 ve 7 Mart'tır; dönüş günleri de 9, 10, 11 ve 12 Mart olur.
- **Konaklama alternatifleri:** Aynı aralık için 5 ve 7 günlük seçenekleri de ayrı başlıklar altında gösterir.
- **Esnek tarih:** Başlangıç ve bitişi ±1–3 gün esnetir. Bu seçenekleri "tarihler esnetilmiş" başlığıyla ayrıca önerir.
- **Bütün ay:** Yalnızca ay seçersen o ayın en uygun günlerini bulur.
- **Çok duraklı rota:** Ankara → Viyana (3 gün) → Prag (4 gün) → Ankara gibi rotalar kurabilirsin. Her bacak için uçak, tren ya da ikisini seçebilirsin.
- **Alternatif şehir:** Bir durağa birden çok şehir ekleyebilirsin (ör. dönüşte İstanbul *ya da* Ankara). Radar en ucuz kombinasyonu seçer.
- **Valizli fiyat:** Kiwi.com'da 20 kg bagaj (ve istenirse kabin valizi) eklenmiş fiyatla arar; sonuçta valizin gerçekten dahil olduğu da kontrol edilir.
- **Bildirim:** İlk sonuç çıkınca, fiyat ayarladığın oranda düşünce, yeni en düşük fiyat görülünce ya da hedef fiyatının altına inince Telegram, e-posta veya ntfy ile haber verir.
- **Kontrol sıklığı:** Her seyahat için "günde bir" ya da "saatte bir" seçilebilir. Günlük seyahatler her sabah 06:00'dan sonra bir kez, saatlik seyahatler her saat taranır.
- Kalkış ve dönüş varışı varsayılan olarak **Ankara** gelir.

Gün sayımı: Her durakta varış ve ayrılış günü dahildir. 4 Mart'ta gidip 9 Mart'ta dönmek 6 gün sayılır.

## Kurulum (bir kerelik, ~15 dakika)

Bilgisayardan yapmak en kolayı. Sonrasında her şeyi telefondan yönetirsin.

### 1. Depoyu oluştur ve dosyaları yükle

1. github.com'da **New repository** ile `bilet-radari` adında bir depo aç.
   - **Public** önerilir: Actions dakikaları sınırsız, Pages ücretsizdir. Seyahat tanımların (şehir ve tarihler) herkese açık olur. Bunu istemiyorsan aşağıdaki "Gizli depo" bölümüne bak.
2. Bu klasördeki her şeyi depoya yükle. Bunun için **Add file → Upload files** yolunu kullanıp klasörün içeriğini sürükleyebilirsin.
   - `.github` klasörü gizli olduğu için bazı bilgisayarlarda sürüklemeye dahil olmaz. Yükledikten sonra depoda `.github/workflows/radar.yml` görünmüyorsa **Add file → Create new file** de. Dosya adına `.github/workflows/radar.yml` yaz ve içeriğini bu klasördeki dosyadan kopyala.
   - Git kullanıyorsan: `git init && git add . && git commit -m ilk && git remote add origin … && git push -u origin main`

### 2. Arayüzü yayınla (GitHub Pages)

Deponun **Settings → Pages** sayfasında **Source: Deploy from a branch**, **Branch: main**, klasör olarak **/docs** seç ve kaydet. Bir iki dakika sonra arayüz `https://KULLANICI-ADIN.github.io/bilet-radari/` adresinde açılır. İlk açılışta demo verisi görürsün.

### 3. Erişim anahtarı oluştur

Arayüzün seyahatlerini depoya kaydedebilmesi ve taramayı başlatabilmesi için:

1. GitHub'da profil resmi → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. **Repository access:** *Only select repositories* → `bilet-radari`.
3. **Permissions → Repository permissions:** **Contents: Read and write**, **Actions: Read and write**.
4. Süreyi istediğin gibi seç (en fazla 1 yıl) ve anahtarı kopyala.

### 4. Telefonda bağlan

1. Telefonda Pages adresini aç → **Ayarlar** → Depo: `KULLANICI-ADIN/bilet-radari`, anahtarı yapıştır → **Bağlan ve kaydet**.
2. Tarayıcı menüsünden **Ana ekrana ekle** de.
3. Örnek Budapeşte seyahati hazır gelir. İstediğin gibi düzenle ya da sil, sonra **Yeni seyahat** ile kendi seyahatlerini ekle.

Anahtar yalnızca o cihazın tarayıcısında saklanır. Başka bir cihazdan kullanacaksan orada da Ayarlar'a girmen gerekir.

### 5. Bildirimleri aç (birini seçmen yeter)

Deponun **Settings → Secrets and variables → Actions → New repository secret** sayfasından ekle:

| Kanal | Gizli değişkenler | Nasıl alınır |
|---|---|---|
| **Telegram** (önerilen) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram'da @BotFather → `/newbot` ile anahtarı al. Botuna bir mesaj yaz, sonra tarayıcıda `https://api.telegram.org/bot<ANAHTAR>/getUpdates` adresini aç ve `"chat":{"id":…}` değerini kopyala. |
| **ntfy** (en kolay) | `NTFY_TOPIC` | Telefona ntfy uygulamasını kur. Tahmin edilmesi zor bir konu adına abone ol (ör. `bilet-radari-k7q2x9`) ve aynı adı buraya yaz. Konu adını bilen herkes bildirimleri görebilir. |
| **E-posta** | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_TO` | Gmail için: `smtp.gmail.com`, `465`, Gmail adresin, Google hesabından alınan **uygulama şifresi**, alıcı adresi. |

### 6. İlk tarama

Uygulamada bir seyahati kaydettiğinde tarama kendiliğinden başlar. Bir seyahatin sayfasındaki **Şimdi tara** düğmesi de taramayı başlatır. Bunlardan bağımsız olarak iş akışı her saatin 17. dakikasında çalışır: "saatte bir" seçilen seyahatleri her seferinde, diğerlerini günde bir kez (`config/settings.json` içindeki `daily_hour`, varsayılan 06:00) tarar. Sırası gelen seyahat yoksa hiçbir şey yapmadan biter. GitHub zamanlanmış görevleri yoğun saatlerde birkaç dakika geciktirebilir. İlerlemeyi deponun **Actions** sekmesinden izleyebilirsin. Bir tarama, seyahatin büyüklüğüne göre 2–10 dakika sürer.

## Fiyat kaynakları ve sınırları

| Kaynak | Ne için | Not |
|---|---|---|
| Kiwi.com ([resmi MCP sunucusu](https://www.kiwi.com/ag/pages/mcp/)) | Uçuşlar (ana kaynak) | Ücretsiz, anahtar istemez. Wizz Air, Pegasus, AJet, THY dahil. Valizli fiyat verir. Kiwi.com sunucuyu yapay zekâ asistanları için açtı; aşırı sorgudan kaçınmak için aynı güzergahta 3 günlük pencereler tek istekle çekilir. Ayrı biletli aktarmalar kapalıdır. |
| Enuygun ([resmi MCP sunucusu](https://ai.enuygun.com/)) | Öne çıkan uçuşlarda canlı karşılaştırma | Ücretsiz, anahtar istemez. 20 kg valizli fiyat verir. Yalnızca her seyahatin en iyi seçenekleri sorulur (seyahat başına en fazla 8, çalışma başına 48). Kapatmak için `price_check: false`. |
| Scrappa ([Google Flights verisi](https://scrappa.co/services/google-flights-api)) | En iyi uçuşların altında bilgi fiyatı | `SCRAPPA_KEY` gizli değeri gerekir. Valiz ücreti hariç olabildiği için toplama, sıralamaya ve bildirimlere katılmaz. Günde en fazla 14, ayda en fazla 440 sorgu (ücretsiz kota 500). |
| Google Flights ([fast-flights](https://github.com/AWeirdDev/flights)) | Uçuşlar (yedek) | Ücretsiz, anahtar istemez. Valiz ücreti Google'ın havayollarından aldığı **tahmini** ücrettir; ödeme ekranındaki ücretle birkaç yüz lira fark edebilir. Resmi olmayan bir yöntemdir; Google sayfa yapısını değiştirirse geçici olarak bozulabilir. |
| SerpApi (isteğe bağlı) | Uçuşlar, yedek | `SERPAPI_KEY` gizli değişkeni eklenirse Google art arda 3 kez yanıt vermediğinde devreye girer. Ücretsiz planda ayda 250 sorgu vardır. 20 kg bagajı fiyata ekleyemez, bu yüzden sonuçlar "valiz hariç" diye işaretlenir. |
| RegioJet | Orta Avrupa'da tren | Anahtar istemez, GitHub sunucularından çalışır. Çekya, Slovakya, Macaristan, Avusturya ve çevresindeki RegioJet trenlerini kapsar; başka şirketlerin trenleri görünmez. |
| Deutsche Bahn (int.bahn.de) | Avrupa'da tren | Deneysel. DB, GitHub sunucularından gelen istekleri engelliyor; ev sunucusu gibi bir ev bağlantısında çalışır. |
| TCDD | Türkiye'de tren | Deneysel. `TCDD_TOKEN` gerekir: ebilet.tcddtasimacilik.gov.tr'de bir sefer ara, tarayıcının geliştirici araçlarında `train-availability` isteğinin `Authorization` başlığını kopyala. Anahtarın süresi zamanla dolar. TCDD yurt dışı IP'leri engelleyebilir; GitHub sunucuları ABD'de olduğundan tarama başarısız olabilir. O durumda taramayı kendi bilgisayarında çalıştırabilirsin. |

Türkiye'den Avrupa'ya doğrudan tren fiyatı otomatik alınamıyor. Bu bacaklarda uçak ya da "ikisi de" seçeneğini kullan.

Tren fiyatlarının yanında euro karşılığı da gösterilir (RegioJet ve DB için satıcının euro fiyatı, diğerleri için günün kuru).

Bir tren bacağının fiyatı hiçbir kaynaktan alınamazsa seyahat yine hesaplanır; o bacak "Fiyat yok" olarak gösterilir ve toplama eklenmez. Avrupa genelini kapsayan Trainline, Omio, ÖBB ve Deutsche Bahn gibi kaynaklar GitHub'ın veri merkezi IP'lerini engelliyor (Aralık 2026'da denendi).

**Sorgu sayısı:** Her gün ve havalimanı çifti bir sorgudur. Saatlik kontrolde bu sayı günde 24 kez tekrarlanır; Google'ın engelleme ihtimali arttığı için saatlik kontrolü birkaç seyahatle sınırlı tut. Saatlik taramada fiyat inip çıkabildiği için "fiyat düştü" bildirimi, son bildirilen fiyata göre hesaplanır; aynı düşüş tekrar tekrar bildirilmez. Örnekteki Budapeşte seyahati yaklaşık 27 sorgu tutar: 9 gidiş günü, 9 dönüş günü ve İstanbul'un iki havalimanı. Bütün ay seçip birden çok alternatif şehir eklersen sayı hızla büyür. Düzenleme ekranı yaklaşık sorgu sayısını gösterir. Tarama başına sınır 400'dür ve Ayarlar'dan değiştirilebilir. Sınır dolarsa önce asıl istediğin tarihler taranır.

## Otel önerileri

Her seyahatin en uygun seçeneğindeki duraklar için, o seçeneğin varış ve ayrılış tarihleriyle Google Otel'de arama yapılır. Anahtar gerekmez.

- Her durak için 20 otel, ucuzdan pahalıya. Fiyatlar gecelik, vergiler dahil, seyahatteki yolcu sayısına göre.
- Misafir puanı 100 üzerinden 80 ve üzeri (Google'da 5 üzerinden 4,0).
- Yalnızca oteller: hostel, kiralık daire ve yatakhane odaları elenir. Otel sayfasında ortak banyo yazıyorsa elenir; özel banyo yazıyorsa belirtilir.
- Kahvaltı dahil ve kahvaltısız en ucuz oda fiyatları ayrı ayrı gösterilir.
- Önce gecelik 150 € sınırıyla aranır; 20 otel çıkmazsa sınır 200 €'ya genişletilir.
- Metro ya da tren istasyonuna 10 dakika yürüme mesafesindeki oteller öncelikli seçilir ve "istasyona yakın" diye işaretlenir. Havalimanından toplu taşıma ve taksi süreleri de yazılır.
- Yorum özeti, Google'ın yorum konusu istatistiklerinden (kahvaltı, konum, temizlik, uyku…) çıkarılır; öne çıkan birkaç misafir yorumu da eklenir.

Oteller günde bir yenilenir ve `data/hotels.json` dosyasında durur. En iyi seçeneğin tarihleri değişirse yeni tarihler için arama bir sonraki çalışmada yapılır. Bir şehir için arama 1–2 dakika sürer; bir çalışmada en fazla 3 şehir/tarih aranır (Google çok sık istekte geçici sınır koyuyor). Sınırlar Ayarlar sayfasından değiştirilebilir, seyahat düzenleyicisinden de seyahat başına kapatılabilir. Bu da resmi olmayan bir yöntemdir; Google sayfa yapısını değiştirirse otel listesi gelmez ama uçuş ve tren taraması etkilenmez.

## Gizli depo kullanmak istersen

1. Depoyu **Private** aç. Actions ayda 2.000 dakika ücretsizdir; günlük tarama için fazlasıyla yeter.
2. Ücretsiz planda gizli depodan GitHub Pages yayınlanmaz. Bunun yerine **Cloudflare Pages** (ücretsiz) → *Create → Pages → Connect to Git* ile depoyu bağla. Build komutunu boş bırak, çıktı klasörü olarak `docs` yaz.
3. Cloudflare'in verdiği adresi bildirim bağlantıları için **Settings → Secrets and variables → Actions → Variables** altında `APP_URL` olarak ekle.

Arayüz verileri yalnızca senin anahtarınla GitHub API'sinden okuduğu için yayınlanan sayfada kişisel bilgi bulunmaz.

## Kendi bilgisayarında çalıştırma

```bash
pip install -r requirements.txt
python -m radar                 # tüm aktif seyahatler
python -m radar --trip ID       # tek seyahat
python -m radar --mock          # ağa çıkmadan demo fiyatlarla dene
python -m pytest tests          # testler
```

Sonuçlar `data/results.json` dosyasına yazılır. Bildirim için yukarıdaki değişkenleri ortam değişkeni olarak tanımla.

## Sorun giderme

- **Arayüzde "GitHub 401/403":** Anahtarın süresi dolmuş ya da izinleri eksik (Contents ve Actions: Read and write).
- **Google Flights (yedek kaynak) 17 Aralık 2026'dan beri sonuç vermiyor:** Google sonuçları sayfaya gömmeyi bıraktı. Ana kaynak Kiwi.com olduğu için tarama etkilenmez. Eski not: `requirements.txt` içindeki `fast-flights` sürümünü en yenisiyle değiştir. Ara çözüm olarak `SERPAPI_KEY` ekleyebilirsin.
- **Actions sonuçları kaydedemiyor (push hatası):** Deponun **Settings → Actions → General → Workflow permissions** ayarını **Read and write permissions** yap.
- **Zamanlanmış tarama durdu:** GitHub, 60 gün boyunca hiç commit almayan açık depolarda zamanlanmış görevleri kapatır. Radar her gün sonuç commit'lediği için normalde olmaz. Olursa Actions sekmesinden yeniden etkinleştir.

## Bağlama Çalıştırıcı (ek uygulama)

`docs/baglama/` klasöründe ayrı bir uygulama vardır. Bilet radarından bağımsız çalışır ve `https://KULLANICI-ADIN.github.io/bilet-radari/baglama/` adresinde açılır. Uzun sap bağlama içindir. Nota görselini (JPEG/PNG) yükleyince yapay zekâ porteyi okuyup parçayı kurar; parça porte üzerinde nota adları ve sözlerle, sapta parmak, tel ve tezene yönüyle gösterilir. Bağlamanı mikrofondan dinler ve yanlış bastığın notaları hata defterine yazar. Parçayı önce küçük parçalara, sonra büyük parçalara, en son tamamına bölerek çalıştırır. İsteğe bağlı Claude API anahtarıyla tempoyu web'den araştırır, notayı uygulamanın biçimine çevirir ve hatalarına göre öneri verir. Kullanımı uygulamanın içindeki "Nasıl kullanılır?" bölümünde anlatılır.

## Dosyalar

- `config/trips.json`: seyahatlerin (arayüz yazar)
- `config/settings.json`: tarama ve bildirim ayarları
- `data/results.json`, `data/history.json`: son sonuçlar ve fiyat geçmişi (tarama yazar)
- `radar/`: tarayıcı (Python)
- `docs/`: arayüz (GitHub Pages)
- `scripts/build_locations.py`: şehir ve havalimanı listesini OurAirports verisinden yeniden üretir

Üçüncü taraf veriler: Havalimanı listesi [OurAirports](https://ourairports.com/data/) (kamu malı). TCDD istasyon listesi [yht-bilet-mcp-server](https://github.com/Cihatata/yht-bilet-mcp-server) (MIT). Uçuş sorgusu [fast-flights](https://github.com/AWeirdDev/flights) (MIT). Bu araç kişisel kullanım içindir; kaynak sitelerin kullanım koşullarına uymak kullanıcının sorumluluğundadır.

### Fiyatı alınamayan tren bacakları

Bazı hatlarda (ör. Budapeşte–Bratislava) trenin fiyatını otomatik almanın kurallara uygun bir yolu yok. Böyle bir bacakta sırasıyla şunlar denenir:

1. **Elle fiyat:** Seyahat düzenleyicisinde o bacak için yazdığın tren fiyatı ("Elle girildi" etiketiyle toplama eklenir).
2. **FlixBus:** Elle fiyat yoksa aynı güzergahın otobüs fiyatı toplama eklenir ("Otobüs" etiketiyle, 20 kg bagaj dahil).
3. Hiçbiri yoksa bacak "Fiyat yok" olarak kalır ve toplama girmez.

Her üç durumda da o günün direkt tren saatleri [Transitous](https://transitous.org) tarifesinden gösterilir (fiyat içermez).
RegioJet zaman aşımına uğrarsa kısa bir beklemeyle bir kez daha denenir.

### Yolculuk, konaklama ve gezi planı

Her seyahatte üç bölüm ayrı ayrı açılıp kapatılabilir; en az biri seçili olmalı. Yolculuk kapalıysa uçuş aranmaz, varış günü ve konaklama süreleri esas alınır.

**Konaklama haritası** önerilen otelleri fiyatlarıyla, havalimanından şehre giden hatları da tek tek gösterir (`radar/airport_lines.py`, `data/transit.json`, 21 günde bir yenilenir). Süre ve sıklık Transitous'tan gelir; orada o şehir yoksa OpenStreetMap güzergahları kullanılır ve sıklık yazılmaz. Özel servis otobüsleri kaynaklarda olmayabilir.

**Gezi planı** hiçbir şehri önceden bilmez, istek anında hazırlar:

- Yerler ve açılış saatleri: Wikivoyage, Wikidata, OpenStreetMap. Ulaşım: Transitous. Hepsi ücretsiz ve anahtarsız.
- `GEMINI_KEY` gizli değeri varsa yerleri Gemini seçer ve günlere dağıtır. Önerdiği yer kaynaklarda doğrulanamazsa plana girmez. Anahtar yoksa yerler bilinirlik sırasına göre seçilir. Gemini'ye otel adı gönderilmez.
- 3 günden uzun kalışta yarım gün outlet, en az iki tam gün varsa bir gün günübirlik gezi eklenir.
- İstekler `config/plans.json`, hazır planlar `data/plans.json` dosyasındadır.
- Seçtiğin otel gezi haritasında her adımda görünür kalır.
- Saatler belli olunca Gemini ikinci kez çağrılır (`radar/extras.py`): gün özeti, her yer için neden/ne/ücret, öğün başına mekan önerisi ve şehirde kaçırılmaması gerekenler. Mekanlar OpenStreetMap'te aranır, bulunamayan "doğrulanamadı" diye gösterilir. Ücretler Gemini tahminidir.
- Ücretli yerlerin resmi sitesi açık kaynaklardan bulunur, site içinde bilet sayfası aranır (`radar/tickets.py`). Adresler yapay zekaya yazdırılmaz.
- Turun gerçekten değer kattığı günlerde GetYourGuide araması önerilir (`radar/tours.py`); fiyat ve tur adı çekilmez, bunun için ortaklık anahtarı gerekir.
- Bütün fiyatların avro ve dolar karşılığı günlük kurla gösterilir (`radar/rates.py`, `data/rates.json`; ECB, eksik para birimleri için [Exchange Rate API](https://www.exchangerate-api.com)).
- Günübirlik gezi, çevredeki turistik yerleri birleştiren bir rotadır ve gerçek seferlerle denenir.
- Gemini yoğunken yedek modelle çıkan plan sonraki taramalarda en çok 3 kez yeniden denenir.
- Her günün haritası uygulama içindedir (Leaflet, OpenStreetMap): numaralı duraklar, gerçek yürüyüş ve toplu taşıma çizgileri, hangi durakta binilip inileceği. Leaflet `docs/vendor` altında depoda durur.
