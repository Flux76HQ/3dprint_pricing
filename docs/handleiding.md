# 3D Print Pricing: handleiding en beheer

> Dit is de uitgebreide handleiding (Nederlands): functies in detail, installatie, instellingen, meldingen, back-up en beheer.
> Een korte presentatie met schermafbeeldingen staat in de [README](../README.nl.md) ([English](../README.md)).

Zelf-gehoste PWA om de **kostprijs van 3D-prints** uit te rekenen en de voorraad en tarieven bij
te houden waar die prijzen op gebaseerd zijn. Inloggen gaat met **passkeys** of, waar die niet kunnen (bijvoorbeeld op een IP-adres in je eigen netwerk), met een **wachtwoord**.

- **3D Modellen** (menu; voorheen *Berekeningen*) — de berekening per model: filament, onderdelen, accessoires (kabels/laders), printerafschrijving en
  energie → totale kostprijs, optioneel met marge voor een adviesverkoopprijs. Opgeslagen berekeningen
  bewaren de prijzen van het moment van opslaan.
- **Bestandslocaties** — het blok *Bestandslocaties* staat bovenaan een 3D-model, direct onder het projectkopje, en onthoudt **waar de bestanden van dit model staan, buiten de app**: plak een link naar *iCloud Drive*, *Google Drive*, *OneDrive* of *Dropbox*, of het pad van een map op je **NAS**: `smb://nas/prints/vaas`, een Windows-netwerkpad `\\nas\prints\vaas`, `file://…` of een pad op een gekoppelde schijf (`Z:\prints\vaas`). De soort herkent de app zelf aan wat je plakt (en je kunt hem aanpassen), en je geeft er eventueel een naam bij (*Slicer-projecten*). Een link of een `smb://`-adres heeft een knop *Openen* (het systeem opent `smb://` in je bestandsbeheer); een netwerkpad of schijfpad kan een webpagina niet openen, dus daar is de knop *Kopiëren* voor (plak het in Verkenner of Finder). Hooguit 12 per model. Het blok *Bestandslocaties* en het blok *Links* **klappen in** (de pijl rechts in de kop; of ze open of dicht staan onthoudt de browser, per blok): ingeklapt toont de kop alleen een **icoontje voor elke link of locatie die er is** (een wolk voor iCloud Drive, Google Drive, OneDrive en Dropbox, een NAS-icoon voor een netwerkpad, een map voor de rest; bij links een 3D-doosje voor het model, een winkelwagentje voor een verkoopkanaal en een schakeltje voor de rest), met de naam en het adres als je erop wijst. Wat je typt, staat meteen in die icoontjes. De app **opent of leest nooit** wat er staat: ze wordt alleen onthouden, zit in de back-up en gaat mee als je het model dupliceert. Er komt alleen toe wat veilig is: een webadres, `smb://`, `file://`, een netwerkpad of een schijfpad; iets als `javascript:` wordt geweigerd. De locaties zijn van jou en staan **niet** in wat andere applicaties via `/api/v1` lezen.
- **Printbestand koppelen** — een berekening houdt twee soorten bestanden uit elkaar. De **bestanden voor de filamentberekening**: koppel bij
  voorkeur het geslicede bestand (`.gcode.3mf`; een los `.gcode`-bestand kan ook), want daarin staan de echte grammen per filament en de printtijd van elke plaat. Print je het object in
  meerdere opdrachten (de voor- en de achterkant apart), voeg dan elk gesliced bestand toe en kies per bestand de plaat of *Alle platen*; *Filament van
  alle bestanden overnemen* telt ze bij elkaar op (hetzelfde filament als één regel, de uren opgeteld) en zet een bestand zonder slicer-gegevens er als
  schatting bij. De **3D-modellen** zijn
  er zoveel als het object onderdelen heeft (bijvoorbeeld de voor- en de achterkant van een lightbox), elk met een eigen naam: STL-bestanden of het
  projectbestand (`.3mf`) uit de slicer. Die zijn om te bekijken en om afbeeldingen mee te maken en tellen niet mee in de berekening; een gesliced
  bestand bevat zelf geen model om te draaien. Alle bestanden blijven bewaard en zijn later te downloaden. Uit een **gesliced 3MF** (Bambu Studio / Orca, “Export plate sliced file”) leest de app de
  echte **gram per filament** en **printtijd**. Die worden standaard **automatisch** verwerkt in de berekening (uit te
  zetten): een filamentregel per filament uit het bestand, gekoppeld aan het filament uit je voorraad met hetzelfde materiaal en de kleur die er het dichtst bij ligt
  (met de prijs daarvan; ligt geen kleur dichtbij, dan blijft de regel *Handmatig*), printtijd naar boven op hele uren, en een printerregel
  met afschrijving en stroom (eerste printer, standaardtarief); handmatig overnemen kan ook met één klik (*Filament overnemen*). Elke filamentregel toont zijn kleur als icoon: die van het gekozen filament, of anders de kleur die het printbestand voor die regel noemt. Is een regel gekoppeld aan een filament met een andere kleurcode dan het bestand noemt, dan staat daaronder ook *Kleur in het bestand* met die oorspronkelijke kleur, zodat je ziet dat de dichtstbijzijnde kleur is genomen (en twee regels op hetzelfde filament uit elkaar houdt). Alleen een kleur die er nauwelijks van te onderscheiden is telt als dezelfde: crème wordt geen wit. Bij het inlezen noemt de lijst met de filamenten van het bestand elk filament, **als de app het kent**, bij zijn Engelse **kleurnaam** en zijn **Bambu Lab-ID**, bijvoorbeeld *PLA #ffffff **Jade White** · ID 10100*. Bambu Studio en Orca zetten alleen het materiaal en de kleurcode van een filament in het bestand en geen kleurnaam, dus de naam komt uit je eigen gegevens: de rol in je voorraad met precies die kleurcode en dat materiaal (met zijn Bambu Lab-ID, of anders dat van de bibliotheek), anders de [filamentbibliotheek](#filamentbibliotheek), en bij een Bambu Lab-profiel anders SpoolmanDB. Hebben meerdere filamenten dezelfde kleurcode (een zwart PLA Basic en een zwart PLA Matte), dan noemt de app geen naam: ze gokt niet. De naam is ook de omschrijving van een regel die geen rol uit je voorraad kreeg (*PLA Jade White* in plaats van *PLA #ffffff*). In een filamentregel kies je
  een **soort uit de voorraad**, niet een losse rol: drie rollen van hetzelfde filament staan er één keer, met wat er samen van over is. De keuzelijst is ook een **zoekveld**: klik erin en typ om de lijst te beperken, op naam (merk, type, kleur), materiaal, **Bambu Lab-ID** (zoals *10101*) of barcode. Met meer woorden moet elk woord passen, in elke volgorde, zonder te letten op hoofdletters of accenten (*bambu 10101*); de pijltjestoetsen en Enter kiezen ook, Escape sluit de lijst. Heeft een soort een Bambu Lab-ID, dan staat het in de naam (*ID 10101*): dat van zijn rollen (het veld *Bambu Lab-ID* van de rol), en heeft geen enkele rol het, dan dat van de [filamentbibliotheek](#filamentbibliotheek) voor dat filament, gevonden via een barcode of via merk, materiaal, type en kleur (in het Nederlands of Engels). Weet de bibliotheek het niet zeker (twee regels met een verschillend nummer) of is het geen Bambu Lab-filament, dan blijft het nummer weg. Vraagt de berekening
  meer van een soort dan er op voorraad is, dan staat er een waarschuwing onder de regels. *Verbruik afboeken* (in de titelbalk van het model) haalt het gewicht van de soort af:
  eerst van de aangebroken rol, de rest van de andere rollen van die soort. Bevat het bestand meerdere platen, dan kies je in het menu *Plaat* één plaat of *Alle platen*: dan worden uren en gram van alle platen bij elkaar opgeteld (hetzelfde filament telt als één regel). Uit een **STL** (of een 3MF zonder
  slicer-data) leest de app het volume en **schat** het gewicht (volume × dichtheid × effectieve vulling);
  de printtijd is dan onbekend, want die volgt niet uit de vorm. Daarnaast bewaar je in het blok *Links* (onder *Bestandslocaties*, boven *Printbestand*) **meerdere links** per model (hooguit 12):
  de pagina van het model zelf (bijv. MakerWorld) en de plekken waar het te koop staat (*Marktplaats*, *Bol.com*, *Etsy*, *Vinted*, *Webshop*, of *Anders* met een eigen naam).
  Een geplakt adres krijgt zijn soort vanzelf (aan de hand van de website); de pagina's worden niet uitgelezen. Een link die je gemaakt hebt staat in het blok als een **knop** met het
  pictogram van zijn soort (het logo bij *Etsy* en *Vinted*; *Marktplaats* en *Bol.com* hebben een eigen pictogram, want hun logo zit niet in de gebruikte verzameling): een klik opent de pagina
  in een **nieuw tabblad**. Achter de knop staan twee pictogrammen: het **potlood** (bewerken: de velden *Soort*, *Adres* en *Naam* komen terug, en het **vinkje** sluit ze weer; dat kan pas als het
  adres met `http://` of `https://` begint) en de **prullenbak** (verwijderen). Een nieuwe link begint met zijn velden. In het overzicht van *3D Modellen* staan de links, op de tegels en in de lijst, als
  knopjes die in een nieuw tabblad openen (de naam van het model opent het model, ook een klik elders op de tegel), en met *Filteren → Gepubliceerd op* zie je wat waar te koop staat. De soort wordt bij de link bewaard, zodat een latere
  koppeling met zo'n verkoopkanaal daar zijn advertentie aan kan hangen; zo'n koppeling is er nu niet.
  **Een model dupliceren**: *Opslaan als kopie* (titelbalk van het model) bewaart wat er nu in het formulier staat, ook wat je nog niet had opgeslagen, als een nieuw model met *(kopie)* achter de naam. Het neemt mee wat bij het model hoort, zodat je niets opnieuw hoeft te maken of te koppelen: de gekoppelde **3D-modellen** en bestanden voor de filamentberekening (dezelfde bestanden: een bestand blijft bewaard zolang een berekening het noemt), **alle afbeeldingen** (de geüploade foto's, de beelden van het 3D-model die je opsloeg met het model en de plaat die ze tonen, en de afbeeldingen die gemaakt zijn, met welke ervan meegaan naar het AI-model en welke het omslag is) en de keuzes erachter (doel, kleur, setting en teksten). De afbeeldingen zijn kopieën: ze verwijderen of opnieuw maken bij het ene model raakt het andere niet. Niet mee gaan wat het AI-model kostte (dat is uitgegeven aan het origineel), en het **verkoopitem** (de titel, tekst, prijs en EAN van een advertentie horen bij één model; zet de kopie zelf te koop).
- **Klanten en bestellingen** — klanten met klantnummer, en een bestelling van een klant met meerdere prints: besteldatum, leverdatum, de klant, een lijst met
  modellen (zoek een berekening op **nummer** of naam; elke berekening heeft een nummer, `#12`), aantallen en de totaalprijs. Per
  bestelling maak je een **factuur** en een **label** en zet je de status op *nieuw*, *wacht op betaling*, *in behandeling*, *verwerkt*, *verstuurd* of *afgehandeld*, of op *geannuleerd* als de bestelling niet doorgaat. Zie *Bestellingen en
  facturen* hieronder.
- **Navigatiebalk (telefoon)** — de balk onderaan gebruikt Material Design-iconen (Pictogrammers, Apache-2.0, mee te leveren onder `frontend/vendor/mdi/`; ingevuld als het onderdeel actief is, anders als omtrek). Onder *Instellingen → Weergave → Navigatiebalk* kies je **iOS-achtig** (zwevend, afgerond, met een schuifregelaar voor het **glaseffect**: 0 is ondoorzichtig, 100 is het doorzichtigst en meest vervaagd) of **Android-achtig** (over de volle breedte aan de onderrand, met een pil achter het actieve icoon). Standaard staat de keuze op **Automatisch**: de app herkent het toestel en kiest Android-achtig op Android en iOS-achtig op andere apparaten. De keuze staat bij je account (`navbar_style`, `navbar_glass`) en geldt op al je apparaten.
- **Titelbalk** — bovenaan elke pagina blijft een balk staan met de titel en de hoofdknop (nieuwe bestelling, klant, rol, …) terwijl je scrolt; op een telefoon houdt hij rekening met de uitsparing van camera en notch (`viewport-fit=cover`, `env(safe-area-inset-top)`).
- **Filament** — je rollen met prijs per rol, gewicht, diameter, print- en bedtemperatuur en wat er nog over is;
  de **barcode** bewaar je als identifier: scan hem met de camera van je telefoon (of een barcodescanner, die typt
  gewoon in het veld). Een bekende barcode wordt gemeld en de gegevens van de vorige rol worden meteen ingevuld (wat je zelf al
  typte blijft staan), zodat je alleen nog opslaat, met erbij hoeveel rollen je er nog van hebt.
  **Een levering in één keer**: *Scannen* (naast *Nieuwe rol*) opent een scanlijst. Scan de rollen na elkaar, met de camera (die blijft
  lezen; dezelfde barcode telt pas opnieuw als hij even uit beeld was, zodat één rol niet dubbel telt) of met een barcodescanner (die typt
  de code en drukt op Enter). Elke scan is één rol: scan je dezelfde barcode nog eens, dan komt er een rol bij, en met − en + pas je het aantal
  aan. Wat een rol wordt, komt van de **nieuwste rol met die barcode** (ook de prijs die je toen betaalde), anders van het filament in de
  **bibliotheek** met die barcode (met de richtprijs, als die er is); de prijs per rol kun je in de lijst aanpassen. Een barcode die geen van
  beide kent, vul je één keer in met het gewone rolformulier (*Gegevens invullen*), waarin het merkveld ook de merken van SpoolmanDB toont, het materiaalveld de materialen van
  het merk voorstelt en het kleurveld de kleuren: kies een kleur en alleen de prijs blijft over (zie *Filamentbibliotheek*); de andere rollen met die barcode volgen daarna vanzelf.
  Met *N rollen toevoegen* komen ze er allemaal tegelijk bij, vol, zonder notities; gaat er iets mis (een onbekende barcode, een ontbrekende
  prijs), dan wordt er geen enkele rol toegevoegd. Hooguit 200 rollen per keer. Op een telefoon start de camera meteen, op een computer pas
  met *Camera gebruiken*. Bovenaan staat de
  **voorraad per soort**: de rollen die je nog hebt met hun gewicht, het totaal per soort en per materiaal (een soort is
  één filament: rollen met dezelfde barcode, of met dezelfde combinatie van merk, type, materiaal, kleur en diameter, ook als de barcodes verschillen: een bijvulling en een rol met spoel van één kleur hebben in de webshop elk een eigen barcode, maar tellen als één soort). Merk (bijvoorbeeld *Bambu Lab*) en **type** (*Matte*, *Basic*, *Silk*) zijn aparte gegevens, maar het **rolformulier heeft geen veld Type meer**: de productlijn zit in de naam van de kleur (*Matte Black*, zoals SpoolmanDB en Spoolman hem noemen). Een bestaande rol houdt zijn type (te zien in de naam en in het filter *Type*), een nieuwe rol krijgt er alleen een als het uit een bestaande regel wordt overgenomen (de bibliotheek, een bekende barcode), en bij het wijzigen van een rol blijft het staan. Het veld *Type* van een bibliotheekregel (*Instellingen → Filamenten*) is er nog wel. Pas je bij een rol met barcode merk, type, materiaal, kleur, gewicht, diameter of temperaturen aan, dan vraagt de app bij het opslaan of de andere rollen met dezelfde barcode ook bijgewerkt moeten worden (alleen wat je veranderde; prijs, wat er nog over is en notities zijn per rol en blijven staan). Bovenaan *Voorraad* en *Rollen* staat een **zoekveld** dat filtert terwijl je typt: op naam (merk, type, kleur), barcode en materiaal, zonder op hoofdletters of accenten te letten; met meer woorden (*bambu zwart*) moet elk woord passen. Met de scanknop ernaast zoek je op een gescande barcode, en wat je typte blijft staan als je tussen *Voorraad* en *Rollen* wisselt. Daarnaast kun je de lijst en de voorraad filteren op **soort** (materiaal), **merk** en **type**; elke keuzelijst past zich aan de vorige keuzes aan. **Dupliceren** (op een rol onder *Rollen*) opent het rolformulier, ingevuld met die rol, met bovenaan *Aantal rollen*: zo voeg je een of meer rollen van hetzelfde filament toe. De nieuwe rollen beginnen vol en zijn niet gearchiveerd; pas aan wat anders is (de prijs, bijvoorbeeld) en ze komen er in één keer bij (alles of niets, hooguit 200). Een rol uit Spoolman dupliceer je in Spoolman. Verbruik van een berekening kun je met één klik van de voorraad afboeken.
  Het menu *Filament* heeft twee onderdelen: **Voorraad** (de soorten, met een spoel-icoon in de kleur van de rol en bovenaan het totaal per materiaal) en **Rollen** (elke rol afzonderlijk). Beide werken als elk ander overzicht (zie *Overzichten*): tegels of lijst, zoeken, filteren op soort, merk en type, en sorteren. Bij *Rollen* zet de schakelaar *Groepeer per soort* de rollen van één soort bij elkaar (drie rollen Bambu Lab Basic Rood onder één kop, met de barcode erbij, zodat twee tinten rood uit elkaar blijven). Binnen een groep staan de rollen in de gekozen volgorde en de groepen staan op volgorde van hun eerste rol: gesorteerd op *Resterend* staat de soort met de leegste rol bovenaan, met die rol als eerste. Zet je de schakelaar uit, dan is het één lijst op die volgorde, en bij gelijk gewicht op naam. De kleur kies je per rol (*Kleur van de rol*); kies je niets, dan wordt hij uit de naam geraden (*zwart*, *Red*, …). Het icoon is in de stijl van de Material Design-iconen getekend, want die hebben geen filamentspoel.
  **Spoelen op de voorraad.** Elke rol heeft op *Voorraad* zijn eigen spoel, en de spoel zegt wat de rol is: **dicht** (een gestippelde rand: er is nog niets af), **open** (de gewikkelde laag is zo dik als wat er nog op zit, dus een bijna lege rol is een dunne spoel; het gewicht staat eronder) of **in een printer** (een blauwe ring en de naam van het slot, bijvoorbeeld *A1*; een bolletje als dat slot nu print). Een rol is dicht zolang het gewicht dat er nog op zit gelijk is aan het gewicht van een nieuwe rol, en open zodra er iets af is; dat wordt uitgerekend, niet opgeslagen. Er zijn drie weergaven: **tegels** (een spoel per soort, met een blauw label *AMS A1*, of *AMS ×2*, en een rijtje kleine spoeltjes voor de rollen), **plank** (een regel per soort met een spoel voor elke rol, zoals je ze op de plank hebt liggen) en **lijst**. Boven de lijst staan **statusknoppen** (*Alles*, *In AMS*, *Open*, *Dicht*, *Bijna op*, elk met het aantal soorten); een soort met zowel open als dichte rollen staat onder beide. *In AMS* staat er alleen als er een live bron is.
  **Nu in de printers.** Is HaspelSync gekoppeld, of de Bambu-cloud de gekozen bron (zie *HaspelSync* en *Bambu Lab Filament Manager*), dan staat boven de voorraad per printer wat er in de slots zit: de spoel in de kleur, de naam, wat er nog op zit en welk slot nu print. Het ververst elke paar seconden zolang de pagina open is, wacht nooit de rest van de pagina op en blijft weg als er geen printer antwoordt. Een rol van de voorraad wordt in een slot herkend via de koppeling die de bron al heeft (bij HaspelSync de Spoolman-spoel, bij de Bambu-cloud de rol zelf); een slot waar geen rol aan gekoppeld is, staat wel in het paneel maar markeert niets in de voorraad. Klik je op een slot, dan toont de voorraad alleen die soort (te verwijderen met het kruisje). Spoelen die nog onderweg zijn (besteld, niet binnen) worden nog niet getoond.
- **Verpakking** — je soorten dozen en ander verpakkingsmateriaal met prijs per stuk, elk met optioneel een **afbeelding** (een foto van de doos of zak, of het logo): kies in het formulier een JPEG, PNG of WebP (op een telefoon kun je meteen een foto maken); hij staat daarna klein in de tegel en in de lijst, en met *Afbeelding weghalen* haal je hem er weer af. De app bewaart een verkleinde kopie (hooguit 800 pixels breed of hoog) zonder de gegevens die een telefoon in een foto zet, in de database; hij zit in de back-up en verdwijnt met de verpakking. Een model kan zijn **gebruikelijke verpakking** hebben (een regel in de berekening onder *Verpakkingsmateriaal*). Die hoort **niet bij de kostprijs** en krijgt **geen marge**: eerst de kostprijs (filament, onderdelen, accessoires, afschrijving printer en energie), daar gaat de marge overheen, en dat is de **kale verkoopprijs** (voor het internet). Daarna wordt de verpakking tegen kostprijs opgeteld (met btw), en dat is de verkoopprijs van het model zoals de berekening hem onderaan toont. Een berekening die je vóór deze wijziging maakte, rekent de verpakking pas anders zodra je hem opnieuw opslaat. Op een **bestelling** begint het model juist *zonder* die verpakking (zie *Bestellingen en facturen*): daar kies je zelf de verpakking met
  *Verpakking toevoegen* (zie *Verpakking op een bestelling*), want bij een grotere bestelling heb je misschien een andere of grotere doos nodig.
- **Onderdelen** — twee lijsten onder één menu. **Onderdelen** zijn extra onderdelen zoals kabeltjes, connectoren en chips;
  **Accessoires** zijn kabels en laders die bij een product horen. Elk item heeft een prijs per eenheid (per stuk, per meter
  of per kg). In een berekening kies je ze per product uit de lijst bij *Andere onderdelen* of *Accessoires* (of vul je een
  regel zelf in); de prijs wordt in de berekening bewaard.
- **Printers** — aanschafwaarde, levensduur in uren (afschrijving per uur) en vermogen.
- **Energie** — tarieven per kWh, met een standaardtarief.
- Licht/donker/systeem, eigen accentkleur, installeerbaar op je beginscherm.

De kostprijs volgt de spreadsheet: `filament + onderdelen + accessoires + afschrijving + energie` (zonder de verpakking: die komt daarna bij de verkoopprijs), elke
regel op hele centen afgerond vóór het optellen. **Machinetijd (afschrijving en stroom) wordt altijd naar boven
afgerond op hele uren**: 3,06 uur rekent als 4 uur.

**Zakelijk verkopen:** over de verkoopprijs (kostprijs + marge) komt **btw** (standaard 21%, per berekening aan te
passen; 0 = geen btw). Inkoopprijzen voer je excl. btw in. De **verkoopprijs van een model** bepaal je in de berekening zelf: kostprijs, **marge**, **btw** en de
**afronding** van de prijs incl. btw (op 5/10/50 cent, hele euro's of eindigend op ,95/,99; het veld *Prijs incl. btw afronden*): de prijs incl. btw wordt dan naar boven afgerond, je marge geldt als *minimum* en de btw wordt uit de ronde prijs gehaald. Een bestelling begint met die prijs (zie *Bestellingen en facturen*). Standaard btw voor nieuwe modellen stel je in onder *Instellingen → Zakelijk → Btw*; de standaard afronding voor nieuwe modellen en de **valuta** kies je (als beheerder) onder *Instellingen → Algemeen*. De valuta (euro, Amerikaanse dollar, pond, enzovoort): alleen de weergave van bedragen en de factuur veranderen, bestaande prijzen worden niet omgerekend, en de SEPA-betaal-QR op de factuur verschijnt alleen bij euro's. Onder *Bedrijfsgegevens* kies je het **papierformaat** van de ingebouwde factuur (A4 of Letter); een eigen sjabloon (PDF of Word) houdt zijn eigen formaat (het onderdeel *Zakelijk* zet je eerst aan onder *Instellingen → Algemeen*). Onder *Instellingen → Algemeen* kun je kostprijs, subtotalen en
marge **blurren** op de berekeningenpagina (ook met de knop “Kosten verbergen” daar), handig als een klant meekijkt. Dat geldt ook in de lijstweergave: de bedragen in de kolom *Kostprijs* zijn dan onleesbaar, de verkoopprijs niet.

## Starten (Docker)

```bash
python scripts/init_env.py --port 6090 --domain print.voorbeeld.nl   # maakt .env met verse geheimen
docker compose up -d
```

Op een server heb je alleen `docker-compose.yml` en `.env` nodig: de app-image wordt van GHCR gepulld
(`ghcr.io/flux76hq/3dprint_pricing`). Is dat package **privaat**, log dan eerst in met een token met
`read:packages` (`echo $TOKEN | docker login ghcr.io -u <gebruiker> --password-stdin`), of maak het package
publiek onder *GitHub → Packages → Package settings → Change visibility*. Zonder toegang faalt de pull met
`denied`/`unauthorized`.

Bouwen uit een checkout (met de `Dockerfile`) kan ook:

```bash
GIT_COMMIT=$(git rev-parse --short HEAD) docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

(`GIT_COMMIT` verschijnt naast het versienummer; zonder staat er `dev`. CI zet hem automatisch. Geef hem altijd mee als je zelf bouwt: een browser bewaart de bestanden van een release
onder versie plus commit, dus twee verschillende builds met dezelfde commit zou hij door elkaar halen. Een `dev`-build wordt nooit bewaard.)

Zonder `--domain` blijven `RP_ID` en `RP_ORIGINS` leeg: de app volgt dan het adres waarop je hem opent, ook een IP-adres, genoeg om het uit te proberen. Een passkey vraagt wel een domein met https (zie hieronder).
Handmatig kan ook: `cp .env.example .env` en de waarden invullen.

Open daarna het adres en doorloop de **onboarding**:

1. Vul de **setupcode** en je naam in.
   - *Wat is het?* Een korte eenmalige code die bewijst dat jij de eigenaar bent, zodat niet de eerste bezoeker de app overneemt.
   - *Waar staat hij?* Op de server, in het bestand `.env` naast `docker-compose.yml`, op de regel `SETUP_CODE=…`. Alles achter het is-teken is de code. `init_env.py` toonde hem na het aanmaken; opnieuw tonen kan met `grep SETUP_CODE .env`.
   - *Waar vul je hem in?* In het veld **Setupcode** op het eerste scherm van de app (dat scherm legt het ook uit), samen met je naam. Je hebt hem alleen voor deze eerste keer nodig.
   - Heb je `SETUP_CODE` in `.env` aangepast terwijl de app al draaide? Voer `docker compose up -d` uit, zodat de app de nieuwe waarde leest.
2. Kies hoe je inlogt: maak een **passkey** aan (vingerafdruk, gezicht of apparaatcode), of kies **een wachtwoord** (minstens 12 tekens). Werkt een passkey niet op het adres dat je gebruikt (een IP-adres, of zonder https), dan zegt het scherm dat en staat het wachtwoord al open.
3. **Bewaar de 8 herstelcodes** — ze worden één keer getoond en werken elk één keer.

Daarna is de onboarding gesloten. Meer passkeys voeg je toe onder *Instellingen → Beveiliging*;
verwijderen of nieuwe herstelcodes vraagt een verse bevestiging (een passkey, of je wachtwoord als je geen passkey hebt).

### Instellingen (`.env`)

| Variabele | Betekenis |
|---|---|
| `WEB_PORT` | Poort van de app; compose publiceert en de app luistert op deze ene waarde |
| `DATA_PATH` | Map op de host voor alle data: de database (`db/`, één SQLite-bestand) en de geüploade bestanden (`uploads/`); blijft bestaan bij herbouwen en updaten. Zie *Waar de data staat* |
| `MAX_UPLOAD_MB` | Grootste STL/3MF-upload in MB (standaard 50) |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Alleen voor de PostgreSQL van de releases vóór SQLite, die de app één keer leest om je data over te zetten (zie *Overstap naar SQLite*); laat ze staan, de volgende release laat ze vallen |
| `RP_ID` | Optioneel. Domein waarop de app draait, zonder schema of poort; passkeys zijn eraan gebonden. Leeg = het adres waarop de app wordt geopend |
| `RP_ORIGINS` | Optioneel. Volledige origin(s), komma-gescheiden, bijv. `https://print.voorbeeld.nl`. Gezet: schrijvende verzoeken van een andere origin worden geweigerd. Leeg = het adres waarop de app wordt geopend |
| `RP_NAME` | Naam die in de passkey-prompt staat |
| `SETUP_CODE` | Eenmalige code voor de onboarding, zodat niet de eerste bezoeker de app overneemt |
| `SESSION_SECRET` | Ondertekent sessiecookies, minimaal 32 tekens |
| `SESSION_HOURS` | Levensduur van een sessie (standaard 24) |
| `VAPID_PUBLIC_KEY` / `VAPID_PRIVATE_KEY` | Sleutelpaar voor push-meldingen (`python scripts/generate_vapid.py`); leeg = meldingen uit. De private sleutel is geheim; een ander paar maakt bestaande aanmeldingen onbruikbaar |
| `VAPID_SUBJECT` | Contactadres voor de pushdiensten (`mailto:…` of https-url); leeg = `mailto:admin@<RP_ID>` (zonder `RP_ID`: `mailto:admin@localhost`; zet het zelf als je meldingen gebruikt) |
| `AI_IMAGES_ENABLED` | `TRUE` toont de optionele functie *AI-afbeeldingen* (zie [AI-afbeeldingen](#ai-afbeeldingen-optioneel)); alles anders, of leeg, laat haar uit. Standaard `FALSE` |
| `PROXY_HOPS` | Aantal reverse proxies ervoor (vertrouwt `X-Forwarded-*`) |
| `WEB_CONCURRENCY` | Aantal Gunicorn-workers (standaard 2) |
| `WEB_THREADS` | Threads per worker (standaard 4); workers x threads verzoeken worden tegelijk afgehandeld |
| `PRINTPRICING_UPDATE_CHECK` | De updatecontrole (zie *Meldingen en updates*). Standaard aan; `false` (ook `0`, `no`, `off`) zet hem uit, voor een installatie die niet naar buiten mag bellen |
| `PRINTPRICING_TAG` | Welke build draait: `latest` (stabiel, standaard), `beta` of een versienummer als `0.26.15`; vervangt `APP_IMAGE`. Dezelfde waarde gaat naar de app, die op `beta` een beta-label toont |

**Camerascannen** (barcode) vraagt, net als passkeys, https en toestemming voor de camera. De app staat de camera alleen voor zijn eigen
adres toe (`Permissions-Policy: camera=(self)`; microfoon en locatie blijven uit). Chrome/Edge/Android gebruiken
hun eigen scanner; Safari/iOS laadt een meegeleverde scanbibliotheek ([ZXing](../frontend/vendor/zxing/README.md), Apache-2.0).
Weigert de telefoon de camera, dan toont het scanvenster de stappen om dat te herstellen (op Android: app-icoon ingedrukt houden → App-info →
Rechten → Camera → *Alleen tijdens gebruik van de app*) en een knop *Opnieuw proberen*; de barcode intypen blijft altijd mogelijk.
Eén barcode hoort bij een *product*: meerdere rollen van hetzelfde filament mogen dezelfde barcode hebben.

**Passkeys vragen https** (behalve op `http://localhost`) en een **domeinnaam**: openen via een IP-adres
werkt niet, en dan log je in met een wachtwoord. Wil je passkeys, zet er dan een reverse proxy met TLS voor en stel `RP_ID`/`RP_ORIGINS` in op
dat domein: een passkey is aan `RP_ID` gebonden, dus zet het vast zodra je passkeys gebruikt. Zonder `RP_ID` en `RP_ORIGINS` volgt de app het adres waarop hij wordt
geopend (`X-Forwarded-Host` en `X-Forwarded-Proto` van je proxy tellen mee); schrijvende verzoeken moeten dan van een pagina komen die de app zelf van dat adres heeft
geleverd. Wijzig je `RP_ID` later, dan werken bestaande passkeys niet meer; log dan in met een herstelcode.

## Home Assistant-app

De app is ook als Home Assistant-app (voorheen add-on) te installeren, voor Home Assistant OS en Supervised. Voeg onder
**Instellingen > Apps > App installeren > Repositories** het adres `https://github.com/Flux76HQ/3dprint_pricing` toe en installeer *3D Print Pricing*.
Home Assistant bouwt de app dan op het apparaat (`homeassistant/Dockerfile`, op de image van dezelfde versie); de stappen voor de gebruiker staan op het
tabblad Documentatie van de app (`homeassistant/DOCS.md`).

- **Eén proces, en één keer twee.** `homeassistant/run.py` start de eigen `entrypoint.sh` van de image (migraties, gunicorn). Alleen bij een installatie van vóór
  SQLite (`/data/postgres` bestaat en `/data/db/printpricing.sqlite3` nog niet) start het daarvóór PostgreSQL 17 (alleen op `127.0.0.1`), zodat de app de data
  één keer kan overzetten; bij elke start daarna draait alleen de app. Stopt een proces, dan stopt het andere en eindigt `run.py`, zodat de watchdog van
  Home Assistant de app herstart. De map `/data` van de app is `DATA_PATH`, ingedeeld als in `docker-compose.yml`: de database in `/data/db`, de
  uploads in `/data/uploads`. De geheimen die in `.env` zouden staan (sessiesleutel, push-sleutels) maakt `run.py` één keer en bewaart
  ze in `/data/secrets.json`; de opties van de app (`rp_id`, `rp_origins`, `setup_code`, `proxy_hops`, `max_upload_mb`, `ai_images_enabled`, `spoolman_url`,
  `update_check`) zijn de variabelen uit `.env.example` met dezelfde betekenis. Een nieuwe variabele in `.env.example` die in Home Assistant instelbaar moet
  zijn, wordt dus ook een optie in `homeassistant/config.yaml`, `run.py` en beide `translations/`.
- **Back-up.** `backup: cold`: Home Assistant stopt de app tijdens een back-up, want een bestand dat beschreven wordt (het -wal-bestand bevat de nieuwste data) is geen consistente kopie. Verplaatsen tussen
  Docker Compose en Home Assistant gaat met de back-up in de app (Instellingen > Systeem). De automatische back-ups van de app (`/data/backups/auto`, zie *Back-up in de app*) staan in de map van de app
  en gaan dus mee in de back-ups van Home Assistant, die daardoor groter worden.
- **Versie.** `version` in `homeassistant/config.yaml` is de versie van de laatste *release*, want de image waarop de app gebouwd wordt bestaat pas vanaf de promotie. De pijplijn
  (`scripts/bump_version.py --sync-addon`) zet hem bij een promotie gelijk met `VERSION`; een pull request raakt hem niet aan. Een wijziging in `homeassistant/` telt als code en verhoogt
  `VERSION` zodra de pull request in `beta` is gemerged.
- **PostgreSQL 17 (alleen voor de overstap).** Hetzelfde hoofdnummer als `postgres:17-alpine` in de compose-file; de Dockerfile vraagt `postgresql-17` met name. Een datamap
  van een ander hoofdnummer opent PostgreSQL niet, en `run.py` weigert te starten in plaats van eraan te komen. De volgende release haalt PostgreSQL uit de Dockerfile.
- **Geen Ingress.** Passkeys zijn gebonden aan het domein waarop de app staat, en de app is gemaakt om op de root van een eigen domein te draaien. Gebruikers
  zetten er voor passkeys een reverse proxy met https voor (poort 6080) en vullen `rp_id` in; met een wachtwoord werkt de app ook op `http://<adres van Home Assistant>:6080`.
- **amd64 en aarch64.** `docker.yml` en `docker-beta.yml` bouwen de image voor `linux/amd64` en `linux/arm64` onder één tag (een manifestlijst); Docker en de
  Supervisor halen zelf de helft die past. `arch` in `config.yaml` heet in Home Assistant `amd64` en `aarch64`. `scripts/test_homeassistant_addon.py` laat de test
  falen zodra de platformen in de workflows en `arch` niet precies gelijk zijn. De job `docker-build` bouwt de image ook voor arm64 (onder QEMU), zodat een
  wijziging die alleen daar breekt op de pull request opvalt; de app-image zelf wordt in CI alleen op amd64 gestart.
- **Test.** De job `docker-build` bouwt de app op de zojuist gebouwde image, start hem met een voorbeeld-`options.json`, wacht op `/readyz` en stopt hem weer
  (afsluitcode 0).

## Installeren als app (iPhone, iPad en Android)

**Android (Chrome, Edge, Samsung Internet) en computer:** open het https-adres; er verschijnt een melding “Installeer de app”,
of kies *Instellingen → Algemeen → App installeren*. Lang drukken op het icoon geeft snelkoppelingen (nieuwe berekening, filament).
Eenmaal geïnstalleerd verdwijnt de melding; kies je “Niet nu”, dan komt ze pas na twee weken terug.

**iPhone/iPad:** iOS biedt geen installatieknop aan, dus de app legt het uit. Open het https-adres in
**Safari → Deel → Zet op beginscherm**. De app start dan schermvullend zonder Safari-balk,
met een eigen icoon en opstartscherm en reageert als een native app:
- **Geen pinch-zoom en geen dubbeltik-zoom**, en **geen zijwaarts vegen**: de pagina schuift alleen verticaal en de
  rand-veeg van iOS (terug/vooruit) heeft niets om naartoe te gaan, want de geïnstalleerde app voegt bij het navigeren
  geen geschiedenis toe.
- De pagina loopt onder de statusbalk; notch, home-indicator en de zijkanten (liggend) worden gerespecteerd.
- Aandachtspunt toegankelijkheid: zoom is hier bewust geblokkeerd. Tekst volgt wel de tekstgrootte van het systeem
  (iOS: Instellingen → Beeldscherm en helderheid → Tekstgrootte). In een gewone Safari-tab kan iOS zoomen soms toch
  toestaan; het gedrag hierboven geldt voor de geïnstalleerde app.
- iOS bewaart icoon en opstartscherm bij het toevoegen: na een wijziging daarvan verwijder je de app en zet je hem opnieuw
  op het beginscherm. Android/Chrome gebruikt `manifest.webmanifest`.

### Meldingen en updates

**Nieuwe versie.** De versie in de zijbalk is die van de code die de pagina echt geladen heeft (de server vult hem in `js/build.js` in), niet het antwoord van de server van dit moment; elke script- en stijl-URL draagt de release (`?v=0.7.3-abc1234`), zodat een oude cache of proxy geen oude scripts met een nieuwe server kan mengen. De app vraagt de server bij het openen, na terugkeren naar de voorgrond en elk kwartier welke versie draait.
Omdat de release in de URL staat, bewaart de browser die bestanden zolang de release draait (`Cache-Control: immutable`) en vraagt hij bij het openen alleen nog de pagina zelf en `sw.js` op; die twee
worden altijd bij de server nagevraagd, en daaraan merkt de browser een nieuwe release. De productafbeeldingen bewaart hij op dezelfde manier (`private`, dus alleen in de browser van wie ingelogd is). De app comprimeert zelf (gzip): een proxy ervoor hoeft dat niet te doen, maar moet `Cache-Control`, `ETag`, `Vary` en `Content-Encoding` ongewijzigd doorgeven. Gemeten cijfers: [`performance.md`](performance.md).
Is die nieuwer dan wat de app geladen heeft, dan verschijnt bovenaan “Nieuwe versie beschikbaar: vX.Y.Z (commit)” met
*Nu bijwerken* en *Later* (een uur rust). Heb je een berekening met niet-opgeslagen wijzigingen open, dan vraagt de app
eerst of je die wilt kwijtraken. *Instellingen → Beheer → Over → Updatecontrole* toont de geïnstalleerde versie en controleert op verzoek.

**Nieuwe release (updatecontrole).** Los van het bovenstaande (dat merkt dat *de server* is bijgewerkt) vraagt de server aan GitHub of er een nieuwere release is dan die hij draait, en meldt dat alleen aan de ingelogde eigenaar: een balk bovenaan (“Nieuwe release beschikbaar: vX (je hebt vY)”) met *Bekijken* (opent *Instellingen → Beheer → Over → Updatecontrole*) en *Later* (voor die versie; een nog nieuwere versie meldt zich weer), en een stip bij *Instellingen* (of *Meer*). Onder *Updatecontrole* staan de geïnstalleerde en de nieuwste versie, wanneer er voor het laatst gekeken is, *Nu controleren*, een link naar de release notes en hoe je bijwerkt; ook staat daar of de controle uit staat, of er nog geen release is, of waarom het mislukte (“limiet van GitHub bereikt (HTTP 403)”, certificaat, time-out, geen verbinding). De app **meldt alleen**: bijwerken, herstarten of downloaden doet hij nooit; dat doe je zelf op de server (zie *Deploy en update*).
- De controle leest de nieuwste gepubliceerde, niet-pre-release **GitHub Release** van deze repository, via de doorverwijzing van `github.com/Flux76HQ/3dprint_pricing/releases/latest` (niet via `api.github.com`, dat per IP-adres maar 60 aanvragen per uur toestaat). De aanvraag draagt een vaste `User-Agent` en niets over jouw installatie: geen versie, geen id, geen gegevens. Een beta-build (`PRINTPRICING_TAG=beta`) ziet dus alleen stabiele releases en nooit een nieuwere beta.
- Het antwoord wordt per worker in het geheugen bewaard: zes uur na een succes, tien minuten na een mislukking; *Nu controleren* slaat dat over maar heeft een ondergrens van 30 seconden. Een mislukking houdt het laatste goede antwoord vast, zodat een gemelde update niet verdwijnt door een storing. Uitzetten: `PRINTPRICING_UPDATE_CHECK=false` in `.env` (dit is een nieuwe, optionele variabele: wie niets doet heeft de controle aan; `docker-compose.yml` geeft `.env` al door).

**Wat is er nieuw.** Na een update laat de app **één keer** zien wat er in de nieuwe release veranderd is en welke fouten zijn opgelost, in de taal van de app: een venster met per versie de onderdelen *Nieuw*, *Verbeterd* en *Opgelost*. Het verschijnt voor iedereen die inlogt, de eerste keer dat de nieuwe versie in die browser draait; heb je meerdere versies overgeslagen, dan staan ze er allemaal in. Terugkijken kan altijd: *Instellingen → Beheer → Over → Updatecontrole → Wat is er nieuw* toont de hele geschiedenis. Dezelfde tekst staat (in het Engels en Nederlands) in de release notes op GitHub. Wie aan de app bouwt, schrijft die tekst per pull request in `changelog.d/` (zie `AGENTS.md`, sectie 6q); de pijplijn maakt er bij de versieverhoging `changelog/<versie>.json` van, en dat bestand zit in de image.

**Push-meldingen (voorbereid).** Zet ze aan met VAPID-sleutels. Draai je alleen Docker, dan maak je ze in de image zelf:
`docker compose run --rm --no-deps app python generate_vapid.py` (of `python scripts/generate_vapid.py` met Python op de host,
of `init_env.py` voor een nieuwe `.env`). Plak de `VAPID_*`-regels in `.env` en start opnieuw: `docker compose up -d`. Zonder sleutels staat het uit en zegt *Instellingen → Notificaties → Meldingen* dat.
**Zodra de app als PWA op het beginscherm staat (iOS en Android) bied de app meldingen meteen aan:** een balk met één knop *Meldingen aanzetten* (de tik is nodig, want iOS en Chrome stellen de toestemmingsvraag alleen na een handeling). Alleen als de server VAPID-sleutels heeft, de browser push kan en dit toestel nog niet is aangemeld; *Niet nu* zet het twee weken uit, en een toestel dat je bewust uitzet onder *Instellingen → Notificaties → Meldingen* wordt nooit uit zichzelf weer aangezet. Is de toestemming al gegeven maar het toestel niet aangemeld (bijvoorbeeld na opnieuw installeren), dan meldt de app het stilletjes aan. Per apparaat zet je meldingen aan onder *Instellingen → Notificaties → Meldingen*; op **iPhone/iPad werkt het alleen voor een geïnstalleerde app
(iOS 16.4 of nieuwer)** en pas na een tik. Er zijn drie echte meldingen: “Versie X is beschikbaar” zodra de server na een update
opstart, *Filament bijna op* en *Print klaar* (alle drie uit te zetten), plus een testknop. Dit zijn de afleveringsvoorwaarden, vastgelegd in `backend/app/push.py` en
afgedwongen door `backend/tests/test_push.py` (project-baseline §11):

| Voorwaarde | Waarde | Waarom |
|---|---|---|
| TTL | 24 uur | een toestel dat een nacht uit stond krijgt het ’s ochtends nog; een week oud bericht is ruis (`pywebpush` zou standaard 0 sturen: weggegooid als het toestel niet bereikbaar is) |
| Urgency | `low` | niets hier is tijdkritisch; `high` zou een schriftelijke reden en een aangepaste test vragen |
| Topic | per soort (`release`, `low_stock`, `print_done_<printer>`, `test`) | een toestel dat lang onbereikbaar was krijgt alleen het nieuwste bericht per soort |
| Geluid | stil (`silent`) | niet tijdkritisch; Safari op iOS negeert `silent`, vandaar de stille uren |
| Focus / Niet storen | nooit doorbreken | geen `requireInteraction`, geen trilpatroon; dat is jouw instelling op je toestel |
| Stille uren | instelbaar rooster | de app ziet de Focus-stand niet; zet hier hetzelfde rooster als je slaap-Focus. Wandkloktijd + tijdzonenaam (volgt zomer/wintertijd), werkt over middernacht heen, **houdt vast en levert daarna alsnog af**, en bij een onleesbare instelling wordt er juist wél verstuurd |
| Testknop | dezelfde functie en voorwaarden | een test die luider of korter leeft dan het echte werk wordt geloofd |

**Filament bijna op.** Je kiest per soort filament of je een melding wilt: vink bij *Filament → Wijzigen* de optie *Melding als dit bijna op is* aan. Dat geldt voor de hele soort: alle rollen van dezelfde soort (dezelfde barcode, of hetzelfde merk, type, materiaal, kleur en diameter) krijgen dezelfde keuze en tellen samen, dus drie rollen van 1 kg zijn één soort met 3 kg. Een nieuwe rol met een bekende barcode begint met de keuze van die soort. De drempel stel je in onder *Instellingen → Notificaties → Meldingen → Voorraadmelding*: één in gram voor alle soorten (standaard 500 g) en, als je wilt, een eigen drempel per materiaal (PLA, PETG, …; leeg = de standaarddrempel). Zakt het totaal van een gevolgde soort tot of onder zijn drempel, na het opslaan of verwijderen van een rol, het boeken van een print, het doorgeven van een materiaal aan rollen met dezelfde barcode, het aanpassen van een drempel of het terugzetten van een back-up, dan volgt één melding met de soorten die laag zijn (de laagste eerst). Een nieuwe melding komt pas als die soort er tussendoor weer boven de drempel kwam, dus een rol die al bijna leeg is die je nog aanpast, meldt niet opnieuw; zet je de keuze voor een soort die al laag is aan, dan hoor je dat meteen. Gearchiveerde rollen tellen niet mee. De melding gaat via de uitgaande wachtrij (`push_outbox`) en komt binnen een minuut aan, met dezelfde voorwaarden als de rest (stille uren, stil, TTL); het opslaan van een rol wacht dus nooit op een pushdienst. In *Voorraad per soort* staat een gevolgde soort onder zijn drempel rood met *bijna op*. De toestand (welke soort al gemeld is) staat in de tabel `low_stock_alerts`.

**Print klaar.** Zet *Instellingen → Notificaties → Meldingen → Print klaar* aan en je krijgt een melding zodra een printer klaar is met printen, zodat je de volgende kunt starten ("Bambu P1S is klaar met printen: Gearbox housing."); tik je erop, dan open je de *Printplanning* (Verkoop), waar de volgende plaat staat. Het is een eigen keuze per persoon en staat standaard uit. Het werkt voor de printers waarbij je onder *Printers* het serienummer van een Bambu Lab-printer hebt ingevuld, en leest de printer via de bron die je gekozen hebt: HaspelSync, of de Bambu-cloud. Anders dan het paneel *Nu in de printer*, dat alleen meeluistert zolang iemand de pagina open heeft, houdt de server de printers in de gaten **zolang minstens één persoon dit aan heeft staan** (één web-worker doet dat, om de 20 seconden; bij de Bambu-cloud blijft de verbinding open, en hij sluit zich vanzelf weer als niemand het meer wil). De app leest alleen en stuurt nooit iets naar een printer. Een melding volgt op een printer die bezig was en nu `FINISH` meldt: een print die mislukt of wordt gestopt geeft geen melding, en een printer die al klaar was toen je het aanzette ook niet. Twee printers die tegelijk klaar zijn geven twee meldingen. De melding gaat meteen via `push.notify`, met dezelfde voorwaarden als de rest (stille uren houden hem vast tot de ochtend). Wat de wachter van elke printer onthoudt (waar hij mee bezig was) staat in de tabel `print_done_state`; het komt niet in de back-up.

Een pushadres dat de pushdienst afwijst (404/410) wordt automatisch verwijderd. De server moet uitgaand **https** naar de
pushdiensten kunnen (o.a. `fcm.googleapis.com`, `web.push.apple.com`, `updates.push.services.mozilla.com`, `*.notify.windows.com`).
*Instellingen → Notificaties → Meldingen → Verbinding met pushdiensten controleren* controleert eerst lokaal je VAPID-sleutels en contactadres (kloppen privé en publiek bij elkaar, is `VAPID_SUBJECT` bruikbaar) en probeert dan vanaf de server de vier pushdiensten (DNS, verbinding op poort 443, https-handshake) en zegt per onderdeel welke stap faalt. Faalt het versturen zelf met een melding als *“Versturen mislukte voordat de pushdienst werd bereikt (…)”*, dan ligt het niet aan het netwerk maar aan die sleutels of aan de aanmelding van het toestel. Zegt de testknop *“De server kan … niet opzoeken (DNS)”* (of *time-out*), dan bereikt de container de pushdienst niet. Vaak staat
het adres op een blocklist van Pi-hole, AdGuard Home of de router: `*.notify.windows.com` (Edge/Windows) staat op veel
privacylijsten, en dan werkt het voor Chrome-op-Android (`fcm.googleapis.com`) wel. Probeer vanaf de server:
`docker compose exec app python -c "import socket; print(socket.gethostbyname('wns2-am3p.notify.windows.com'))"`
en `docker compose exec app python -c "import urllib.request as u; print(u.urlopen('https://fcm.googleapis.com').status)"`
(een 404 is hier goed: de dienst antwoordt). Zet de adressen op de allowlist van je DNS-filter of geef de container een
andere DNS-server (`dns:` bij de service in `docker-compose.yml`). Een melding op een toestel waarvan de pushdienst
geblokkeerd is, komt niet aan; de andere toestellen worden gewoon bediend.

### Iconen en opstartschermen

Het beginschermicoon (`icons/apple-touch-icon.png`, 180 px, volledig gevuld en zonder transparantie; iOS rondt de hoeken zelf af; één `<link>` zonder `sizes`, zoals bij een bewezen werkende PWA, en ook bereikbaar op `/apple-touch-icon.png`), het favicon en de
19 opstartschermen (`frontend/splash/`, donker, per apparaatformaat) komen uit `frontend/icons/icon-mark.svg`:
`pip install playwright pillow && python scripts/generate_pwa_assets.py` (zet desnoods `CHROMIUM_PATH`). De server zet de release en bij elke paginalaad een tijdstempel achter de icoon-URL (`apple-touch-icon.png?v=…`), want iOS onthoudt het icoon (of het mislukken ervan) per URL en per website: zo gebruikt een pin op het beginscherm altijd het icoon van het moment, en haalt een iPhone na een update een nieuwe op, ook als er eerder iets misging (bij een iPad kan het wel lukken en bij een iPhone niet). Zie je op iOS nog een leeg of oud icoon: verwijder de app van het beginscherm, sluit Safari helemaal en voeg hem opnieuw toe; iOS bewaart het icoon van het moment waarop je hem toevoegde. Het script schrijft
ook de `<link>`-regels voor de opstartschermen in `index.html`; het manifest bevat alleen PNG-iconen (een SVG-regel kan iOS kiezen en geeft dan een leeg icoon); `backend/tests/test_pwa_assets.py` bewaakt dat bestanden, formaten en links kloppen.

## Lokaal ontwikkelen

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements-dev.txt
python scripts/setup_hooks.py                # pre-commit: versiecheck + agent-instructions
cd backend && PYTHONPATH=. python -m pytest -q
```

De databasetests draaien op een tijdelijk SQLite-bestand per test en hebben geen server nodig. Alleen `test_pg_import.py` (de eenmalige overstap) leest uit een echte
PostgreSQL: zet `TEST_DATABASE_URL`, of draai als root met PostgreSQL geïnstalleerd; dan start de testsuite een tijdelijke cluster. Zie [`AGENTS.md`](../AGENTS.md) voor de werkafspraken.

## Operationele documentatie

### Draaien en stoppen
`docker compose up -d` · `docker compose down` (data blijft in `DATA_PATH`) · logs: `docker compose logs -f app`.

### Instellingen → Beheer → Over (alleen beheerders)
De pagina *Over* laat zien wat er draait. Bovenaan staan vier gegevens, elk met een kopje: **Versie** (de versie die draait), **Database** (het gezondheidswoord *Gezond*, *Let op* of *Probleem*; klik erop voor de details onder *Systeem*), **Laatste back-up** (*Vandaag*, *Gisteren*, *5 dagen geleden* of *Nog geen*, rood als hij ouder is dan 30 dagen; klik erop voor *Back-up*) en **Updates** (*Je hebt de nieuwste versie* of welke versie er beschikbaar is). Daaronder:

- **Updatecontrole**: de geïnstalleerde en de nieuwste versie, en *Nu controleren* (zie *Meldingen en updates*).
- **Over deze app**: versie, commit en kanaal (stabiel of beta), wanneer deze werker is gestart en hoe lang hij draait, de versies van Python en Flask, en welke optionele functies aan staan.

### Instellingen → Beheer → Systeem (alleen beheerders)
De pagina *Systeem* laat zien hoe gezond de database is en hoe de app ermee verbonden is; onderaan staat *Opruimen* (zie *Fabrieksinstellingen*).

- **Gezondheid van de database**: één woord (*Gezond*, *Let op* of *Probleem*) boven een lijst van snelle controles: antwoordt de database, hoe lang duurde het om de schrijfsleutel te krijgen (meer dan 0,5 s betekent dat iets anders hem lang vasthoudt), staat het bestand in WAL-modus, bewaakt de database verwijzingen tussen tabellen, zijn alle migraties toegepast (een ontbrekende of gewijzigde migratie is een fout), staat het bestand op een lokaal bestandssysteem (NFS, SMB en FUSE, zoals Unraids `/mnt/user`, geven een waarschuwing), is er genoeg vrije schijfruimte, is het WAL-bestand niet te groot en is de laatste automatische back-up gelukt (uitgeschakeld is een keuze, geen waarschuwing). De knop *Uitgebreide controle uitvoeren* leest de hele database na (`quick_check` en een zoektocht naar rijen die naar niets verwijzen) op een eigen verbinding, zodat de app intussen gewoon schrijft. *Kopieer diagnose* zet versie, controles, koppeling, laatste back-up en updatestand als platte tekst op het klembord (zonder wachtwoorden, sleutels of het wachtwoord van de oude PostgreSQL), om bij een probleem mee te sturen; lukt het klembord niet, dan staat de tekst in een veld om met de hand te kopiëren.
- **Actieve koppeling met de database**: het bestand waarmee de app nu verbonden is (pad, grootte), de logboekmodus, het bestandssysteem, de **laatste back-up** en de stand van de oude PostgreSQL-koppeling; achter *Meer details*: het stuurprogramma, schrijven naar schijf, de wachttijd op de schrijfsleutel, bewaakte verwijzingen, vrije schijfruimte, het werkproces, de toegepaste migraties en het aantal rijen per tabel. De oude PostgreSQL-koppeling (*niet ingesteld*, *eenmalig overgezet op …* of *ingesteld maar niet gebruikt*; het adres staat er zonder wachtwoord).

De **laatste back-up** is de nieuwste van drie dingen: een kopie in `DATA_PATH/backups` (die `scripts/update.sh` daar zet), de nieuwste automatische back-up in `DATA_PATH/backups/auto` (zie *Automatische back-ups*) of de laatste back-up die in de app is gemaakt (de app onthoudt dat tijdstip ook in `app_state`). Is de laatste ouder dan 30 dagen, of is er nog geen, dan staat er een waarschuwing in de kaart; het gezondheidswoord verandert daar niet van, zodat een nieuwe installatie niet meteen op *Let op* staat.

Dezelfde gegevens staan in `GET /api/about` (alleen beheerders); `POST /api/about/check` is de uitgebreide controle.

### Health checks
- `GET /healthz` — proces leeft (gebruikt door de container-healthcheck).
- `GET /readyz` — proces draait **en** de database antwoordt (503 anders).
- `GET /api/version` — draaiende versie.

### Waar de data staat
Alles staat in **één map op de host**, `DATA_PATH` (op een server bijvoorbeeld `/srv/printpricing`, op Unraid `/mnt/cache/appdata/printpricing`):

```
/srv/printpricing/db         de database: printpricing.sqlite3 (met tijdelijk een -wal- en -shm-bestand ernaast zolang de app draait)
/srv/printpricing/uploads    de geüploade STL/3MF-bestanden
/srv/printpricing/backups    de kopieën die `scripts/update.sh` maakt, en in backups/auto de automatische back-ups van de app (elke 12 uur, de nieuwste 14)
/srv/printpricing/postgres   de database van de releases vóór SQLite (alleen als je daarvan komt; zie Overstap naar SQLite)
```

**Zet `DATA_PATH` op een lokale schijf.** SQLite heeft werkende bestandsvergrendeling en gedeeld geheugen nodig. Een netwerkshare (NFS, SMB) of een FUSE-mount heeft die niet altijd, en dan kan een
database beschadigd raken. Op Unraid is `/mnt/user/...` zo'n FUSE-mount: gebruik het pad van de pool zelf, `/mnt/<pool>/appdata/printpricing` (bijvoorbeeld `/mnt/cache/...`; ZFS, Btrfs en XFS zijn lokaal), of `/mnt/diskN/...`, of maak `appdata` een exclusieve share (hieronder). De container waarschuwt bij het opstarten als de map op zo'n bestandssysteem staat
(*WARNING: the database folder … is on a network or FUSE file system*), en *Instellingen → Beheer → Systeem* zet dan *Bestandssysteem* op *Let op*. Open het databasebestand niet met een ander programma om erin te schrijven terwijl de app draait; de indexen op namen gebruiken een functie die alleen de app registreert
(`lower_u`), dus een gewone `sqlite3`-opdrachtregel meldt *unknown function* bij een schrijfactie of `integrity_check`. Lezen kan wel; kopiëren doe je met `backup_db.py` (zie *Back-up en herstel*).

**Unraid: weg van `/mnt/user`.** Staat `DATA_PATH` nu op `/mnt/user/appdata/printpricing`, dan zijn het dezelfde bestanden als op de pool: er hoeft niets gekopieerd te worden. Maak eerst een back-up en kies dan een van twee:
- *Het pad van de pool.* Controleer met `ls -d /mnt/*/appdata/printpricing` dat de map alleen op de pool staat (en op `/mnt/user`, de FUSE-weergave ervan), niet ook op een `/mnt/diskN`. Stop de app, zet `DATA_PATH` op `/mnt/<pool>/appdata/printpricing` en start opnieuw.
- *Een exclusieve share* (Unraid 6.12 en later); `DATA_PATH` blijft dan zoals het is. Zet onder *Settings → Global Share Settings* *Permit exclusive shares* op *Yes* (daarvoor moet de array stoppen). Een share die helemaal op één pool staat, krijgt op de pagina *Shares* *Exclusive access: Yes*, en `/mnt/user/appdata` gaat dan rechtstreeks naar de pool. Staat er nog een (lege) `appdata`-map op een arrayschijf, dan blijft het *No*.

Geef in beide gevallen de share `appdata` als primaire opslag de pool en als secundaire opslag *None*: anders zet de mover de database op de array. Daarna staat bij *Bestandssysteem* `zfs`, `btrfs` of `xfs` en is de waarschuwing bij het opstarten weg.

Het zijn gewone mappen, **geen Docker-volumes**: `docker compose down -v`, een `docker system prune --volumes`, opnieuw bouwen en updaten raken ze niet (een test, `test_deploy_layout.py`, laat
de CI falen als de compose-file ooit een volume voor de data gebruikt). De app-container ziet `DATA_PATH` als `/data`; de `db`-container (alleen voor de overstap) mount alleen `DATA_PATH/postgres`.
**`DATA_PATH` is altijd een absolute map van de Docker-host, nooit `./data`.** Een relatief pad wordt opgelost door het hulpmiddel dat de stack start, niet door de app: een hulpmiddel dat bij elke deploy een verse checkout maakt, begint met een lege database, en Dockhand op Unraid zette `./data` in een map in het RAM-geheugen van de host (`/appdata/...` in plaats van `/mnt/user/appdata/...`), die bij de volgende herstart leeg is. Compose weigert te starten zonder `DATA_PATH`. Start de app-container met een relatief pad, dan zegt hij dat bij het opstarten (*WARNING: DATA_PATH is …, a relative path*); start hij zonder
`/data`-mount, dan zegt hij ook dat (*WARNING: /data is not a mounted folder*), want de uploads verdwijnen dan met de container.

**Staat de data in een andere map dan `DATA_PATH`?** Controleer waar de data echt staat (zolang de `db`-container er nog is, vertelt zijn mount dat):
```bash
docker inspect $(docker compose ps -aq db) --format '{{range .Mounts}}{{.Source}} -> {{.Destination}}{{"\n"}}{{end}}'
```
Moet de bron `DATA_PATH/postgres` zijn en is dat niet zo, zet dan in `.env` een absolute `DATA_PATH` en draai op de host `sh scripts/migrate_data.sh` (of `--check` om alleen te zien wat er zou gebeuren). Dat stopt de stack, kopieert `postgres/`, `uploads/` en `backups/` naar `DATA_PATH`, controleert de kopie en laat de oude map staan (hij zegt waar). Daarna `docker compose up -d`. `scripts/update.sh` doet dit zelf vóór de update; een update via Dockhand voert dat script niet uit, draai het daar één keer met de hand. Staat er in `DATA_PATH/postgres` al een database, dan weigert het script: kies zelf welke je houdt.

**Overstappen van oudere versies.** Tot en met 0.26.10 stonden de uploads in `DATA_PATH/app/uploads`. Bij de eerste start na de update verplaatst de container ze zelf naar `DATA_PATH/uploads` (ook de bestanden met een spatie of punt in de naam; een bestand dat daar al
staat wordt nooit overschreven, het oude blijft dan staan, en de lege map `app/` verdwijnt). De database bleef al in `DATA_PATH/postgres`, dus daar verandert niets. Zorg dat `DATA_PATH` in `.env` naar dezelfde map wijst als voorheen.

### Overstap naar SQLite
Tot en met 0.26.22 draaide de app op PostgreSQL (een tweede container, `db`, met de data in `DATA_PATH/postgres`). Sindsdien is de database één SQLite-bestand, `DATA_PATH/db/printpricing.sqlite3`.
Je hoeft niets te doen: bij de eerste start na de update ziet de app dat er geen SQLite-bestand is maar wel een PostgreSQL-database met data, en zet die **één keer** over, tabel voor tabel
(`backend/app/pg_import.py`, aangeroepen door `backend/migrate.py` vóór de server start). Het gaat rechtstreeks uit de oude database, niet via de back-up in de app, dus ook de gebruikers, passkeys, wachtwoorden,
herstelcodes, facturen en nummering komen mee, en iedereen blijft ingelogd zoals hij was ingelogd.

- **Veilig.** Het nieuwe bestand wordt onder een tijdelijke naam gebouwd, gecontroleerd (zelfde aantal rijen per tabel, elk opgeslagen bestand byte voor byte gelijk, geen verwijzingen naar niets, `integrity_check`)
  en pas dan op zijn plek gezet. Mislukt iets, dan staat er geen half bestand, zegt de container waarom en stopt hij; bij de volgende start wordt het opnieuw geprobeerd. De oude PostgreSQL-data wordt alleen gelezen, nooit gewijzigd of verwijderd.
- **Overgeslagen.** Wat maar minuten leeft: inlog-uitdagingen, een herstel of een afbeeldingenreeks die op dat moment liep.
- **Je eigen compose-bestand hoeft niet mee te veranderen.** Een `docker-compose.yml` van vóór deze release zet `DATABASE_URL` naar de PostgreSQL; de app leest dat als het adres om uit te importeren
  (de nieuwe naam is `LEGACY_DATABASE_URL`, zelfde waarde). Wie zijn compose-bestand toch bijwerkt (Dockhand, Unraid-stack), vervangt het door dat van deze release. Staat er géén van beide variabelen in en ligt er wel een
  `postgres/`-map, dan stopt de container met de melding *… holds the PostgreSQL database of an earlier release …* (en start opnieuw, tot je dat verhelpt): zet de variabele terug, of gebruik het compose-bestand van deze release.
- **De `db`-container blijft in deze release** (alleen om uit te lezen) en gaat in de volgende release weg, samen met `POSTGRES_*` in `.env` en de importer. Wacht met die volgende release tot de overstap gelukt is: een installatie die direct
  naar die release springt, weigert te starten in plaats van leeg te beginnen (*… holds the PostgreSQL database of an earlier release*).
- **Terug.** `DATA_PATH/postgres` blijft staan. Wil je terug naar de vorige release, zet dan `PRINTPRICING_TAG` op de oude versie; wat je na de overstap in SQLite hebt ingevoerd staat dan niet in de oude database.
  Ruim `DATA_PATH/postgres` zelf op als alles naar wens werkt: `rm -rf "$DATA_PATH/postgres"` (na `docker compose stop db`).
- **Een installatie van veel releases terug** wordt eerst bijgewerkt met de oude PostgreSQL-migraties (`backend/app/migrations_legacy/`) en dan overgezet.
- **Home Assistant.** Daar start `run.py` PostgreSQL alleen voor die ene start (zie *Home Assistant-app*). Een nieuwe installatie heeft geen PostgreSQL meer.

### Deploy en update
```bash
sh scripts/update.sh        # maakt eerst een kopie van de database in DATA_PATH/backups en doet dan pull + up
# of met de hand:
docker compose pull && docker compose up -d
```
`scripts/update.sh` bewaart de database als `DATA_PATH/backups/pre-update-JJJJ-MM-DD-UUMMSS.sqlite3.gz` voordat er iets wordt vervangen (een installatie die nog op PostgreSQL draait krijgt een `.sql.gz`-dump) (daarna verhuist `scripts/migrate_data.sh` data die in een andere map dan `DATA_PATH` staat); mislukt of is die kopie leeg, dan stopt de update. Die kopieën staan in dezelfde map als de data die ze beschermen:
kopieer ze nu en dan van de server af. Terugzetten: zie *Back-up en herstel*.
CI verhoogt bij elke gemergde pull request in `beta` die code wijzigde `VERSION` met 0,1 (een label `version:major` of `version:patch` op de pull request kiest een ander deel) en publiceert dan `:beta` (en `:beta-<sha>`), zonder release: zet `PRINTPRICING_TAG=beta` in `.env` om de beta te draaien, met een aparte datamap.
CI publiceert bij elke promotie naar `main` (een pull request vanuit `beta`) `:latest`, en `:X.Y.Z` plus een GitHub Release (met notities) wanneer
`VERSION` van `beta` een nieuwe versie heeft; de promotie zelf verhoogt hem niet. Een versie-image wordt nooit overschreven. Migraties draaien bij het opstarten
vóór de server verkeer krijgt; de container stopt als een migratie faalt of een toegepaste migratie is gewijzigd.
Hosten op de gedeelde Flux76-server: zie `shared/infrastructure/adding-an-app.md` in App-Guidance.

**Zie je na een update nog de oude app?** Controleer de draaiende versie in de zijbalk (onder de naam, als `vx.x.x (commit)`), onder *Instellingen* (onderaan) of met
`curl http://<host>:<poort>/api/version`, en vergelijk met de laatste release op GitHub. Staat daar een oudere versie:
- `docker compose up -d` pullt een image die al lokaal bestaat **niet** opnieuw; gebruik `docker compose pull && docker compose up -d`.
  Een eerder lokaal gebouwde `…:latest` heeft voorrang tot je pullt.
- Controleer of `PRINTPRICING_TAG` in `.env` niet op een oude versie staat; zet hem desnoods op `latest`. Een oude `APP_IMAGE` in `.env` wordt niet meer gelezen.
- Draait alles goed maar toont je browser oude schermen, ververs dan één keer hard (de service worker haalt de pagina altijd
  eerst van het netwerk; alleen bestanden met de draaiende release in hun URL komen uit zijn cache, en die van een vorige release ruimt hij op).

### Back-up en herstel
```bash
# back-up (SQLite's eigen online back-up: één consistent moment, ook terwijl de app schrijft)
docker compose exec -T app python backup_db.py /data/backups/backup-$(date +%F).sqlite3
# herstel (app gestopt): zet de kopie op de plek van het databasebestand en haal het -wal- en -shm-bestand weg
docker compose stop app
rm -f "$DATA_PATH"/db/printpricing.sqlite3-wal "$DATA_PATH"/db/printpricing.sqlite3-shm
cp "$DATA_PATH/backups/backup-2026-01-01.sqlite3" "$DATA_PATH/db/printpricing.sqlite3" && docker compose start app
```
`backup_db.py` weigert een bestaand bestand te overschrijven en controleert de kopie met `integrity_check`. Een gewone `cp` van het databasebestand terwijl de app draait is **geen** consistente kopie (de nieuwste data kan nog in het
-wal-bestand staan); stop de app eerst, of gebruik dit commando. De kopie bevat **niet** de geüploade STL/3MF-bestanden: die staan in `DATA_PATH/uploads`. Back die map ook
op (`tar czf uploads.tgz "$DATA_PATH/uploads"`), of stop de stack en kopieer heel `DATA_PATH` (dat is dan alles in één
keer). Een berekening zonder terugkomend bestand blijft werken; alleen “Downloaden” geeft dan een melding.
De back-up bevat je passkey-publieke sleutels en gehashte herstelcodes, geen geheimen (ook de OpenAI-sleutel van de optionele AI-afbeeldingen niet). Bewaar `.env` apart (in je wachtwoordmanager): zonder `SESSION_SECRET` log je gewoon opnieuw
in, maar `RP_ID` moet gelijk blijven.

### Runtime-architectuur
Eén app-container (Gunicorn serveert API **en** de statische PWA; deze release heeft daarnaast nog de oude PostgreSQL-container voor de overstap). Data: één SQLite-bestand in
`DATA_PATH/db` (WAL-modus; elke transactie neemt de enige schrijfsleutel van het bestand, zodat twee workers elkaar nooit kunnen kruisen) en geüploade printbestanden in `DATA_PATH/uploads` (de database bewaart per bestand de metadata
en wat eruit is gelezen). Bestanden die nooit aan een berekening zijn gekoppeld worden na een dag opgeruimd.
De container start als root om de rechten van de gemounte map te zetten en draait daarna als gebruiker `app`.

| Onderdeel | Taak |
|---|---|
| `backend/app/calc.py` | de kostprijsberekening (`Decimal`, afronden per regel) |
| `backend/app/auth.py`, `webauthn.py` | passkeys (ES256, controle door de bibliotheek `py_webauthn`), herstelcodes, sessies, step-up |
| `backend/app/api.py` | printers, tarieven, filament, verpakking, onderdelen, accessoires, berekeningen, voorkeuren |
| `backend/app/files.py`, `printfile.py` | upload/download van STL/3MF en het uitlezen ervan (slicer-gegevens of volume) |
| `backend/app/db.py`, `migrations/` | migratierunner (vooruit-only, checksum-bewaakt) |
| `frontend/` | statische PWA zonder buildstap, plus service worker voor offline schil |
| `backend/app/static_files.py` | de bestanden van `frontend/`: release in elke URL, één keer gecomprimeerd, en wat de browser mag bewaren |

### Limieten buiten de repository
Alles wat een verzoek onderweg naar de app kan weigeren, met de waarde die de app nodig heeft:

| Limiet | Waarde die de app nodig heeft | Beperkt |
|---|---|---|
| Maximale request-body (proxy/CDN) | ≥ `MAX_UPLOAD_MB` + 1 MB (standaard 51 MB); voor het herstellen van een back-up met printbestanden zo groot als die back-up | uploadlimiet van de app; Cloudflare Free stopt bij 100 MB, nginx staat standaard op 1 MB (`client_max_body_size`) |
| Request-timeout (proxy/CDN) | ≥ 120 s | een groot 3MF uitlezen of een factuur maken duurt even. Gunicorn zelf breekt een lang verzoek niet meer af: met threads (`--worker-class gthread` in `deploy/entrypoint.sh`) is `--timeout 120` de tijd dat een worker mag zwijgen voor hij vervangen wordt, niet de duur van één verzoek |
| `Origin`-header op schrijvende verzoeken doorgeven | verplicht ongewijzigd | origin-check tegen `RP_ORIGINS` |
| `X-Forwarded-For/-Proto/-Host` doorgeven | aantal proxies = `PROXY_HOPS` | rate-limit op de setupcode per client-IP |
| TLS | verplicht (behalve `localhost`) | WebAuthn, installeren, camera en push werken alleen in een secure context |
| Uitgaand https vanaf de app-container | naar de pushdiensten (zie hierboven) | het versturen van push-meldingen; zonder dit falen ze zonder dat de app het merkt, behalve in de testknop |
| Vrije schijfruimte in `DATA_PATH` | ruim 14 keer een back-up met printbestanden (ongeveer 14 keer de map `uploads/` plus de database), plus de back-ups die je zelf maakt | de back-ups in `DATA_PATH/backups/auto` (een handmatige blijft staan tot je hem verwijdert); past er geen meer bij, dan meldt de app dat in *Instellingen → Beheer → Back-up* (en bij de gezondheid onder *Systeem*) en blijven de bestaande staan |

Er zit geen CDN of proxy in deze repository; wat ervoor staat bepaalt de werkelijke ceilings.

## Wachtwoord en tweestapsverificatie (optioneel)

Standaard **uit**; passkeys blijven de aanbevolen manier van inloggen en werken altijd, ook als je een wachtwoord instelt. Een wachtwoord is de weg
voor plekken waar een passkey niet kan werken (een IP-adres in je eigen netwerk, of zonder https). De eigenaar kan er bij de onboarding mee beginnen; daarna zet je
het aan onder *Instellingen → Beveiliging → Wachtwoord en tweestapsverificatie*, en een uitgenodigde gast kiest het zelf.

- **Een wachtwoord** (minstens 12 tekens) is genoeg om in te loggen. Het vraagt alleen dat je ingelogd bent (het moet ook werken op een toestel zonder passkey).
- **Tweestapsverificatie** is een aparte keuze, onder dezelfde kaart: je koppelt een authenticator-app (TOTP, 6 cijfers) en krijgt 8 back-upcodes (elk één keer bruikbaar).
  Daarna komt er pas een sessie nadat wachtwoord én code kloppen. Aanzetten vraagt alleen een sessie; uitzetten, nieuwe back-upcodes en alles wat je wachtwoord raakt vragen een verse bevestiging.
- **Bevestigen** doe je met een passkey, of met je wachtwoord (plus een code uit de app of een back-upcode als je tweestapsverificatie hebt); dat telt voor de blokkade net als inloggen.
- **Blokkade.** Na 5 mislukte pogingen blokkeert wachtwoord-login 15 minuten (daarna steeds langer); een passkey blijft werken.
- **Niet buitengesloten.** Het wachtwoord uitzetten kan alleen als je een passkey hebt, en je laatste passkey verwijderen alleen als je een wachtwoord hebt.
  Bij een eigenaar die met een wachtwoord begon zijn de herstelcodes de weg terug als het wachtwoord kwijt is; bewaar ze. Nieuwe herstelcodes maak je met je wachtwoord als je geen passkey hebt.

Wachtwoorden zijn met argon2id gehasht; het TOTP-geheim staat versleuteld met een sleutel afgeleid van `SESSION_SECRET`. Wijzig je
`SESSION_SECRET`, dan werkt de tweestapscode niet meer: zet tweestapsverificatie uit met een passkey of een back-upcode en stel hem opnieuw in.

## Gebruikers en rollen

De app is voor één bedrijf, maar er kunnen meer mensen mee werken. Wie de app instelt (de onboarding) is de **eigenaar**: een beheerder die nooit kan worden verwijderd, teruggezet of tot gewone gebruiker gemaakt, zodat de installatie altijd een beheerder heeft. Iedereen die later komt, krijgt een uitnodiging van een beheerder. Er zijn twee rollen; wat een rol mag staat op de server vast (`backend/app/access.py`), het verbergen van een tabblad op het scherm is alleen beleefdheid.

| | Gebruiker | Beheerder |
|---|---|---|
| Berekeningen, bestellingen, facturen en labels maken, klanten, voorraad, printers, tarieven, filamentbibliotheek, printbestanden | ✅ | ✅ |
| Eigen voorkeuren (taal, thema, meldingen, stille uren), eigen passkeys, wachtwoord en herstelcodes | ✅ | ✅ |
| Bedrijfsgegevens, btw en afronding, drempels voor *filament bijna op*, factuursjabloon, logo en labelsjablonen wijzigen | ❌ | ✅ |
| Gebruikers uitnodigen, nieuwe inloglink maken, beheerder maken, verwijderen | ❌ | ✅ |
| Back-up en herstel, fabrieksinstellingen, updatecontrole en melding *nieuwe versie*, OpenAI-sleutel | ❌ | ✅ |

Wat een gewone gebruiker ziet maar niet wijzigt (bijvoorbeeld de btw bij een nieuwe bestelling of de bedrijfsgegevens op een factuur) komt uit de gedeelde bedrijfsinstellingen. Een gewone gebruiker kan wel facturen maken: die gebruiken de bedrijfsgegevens van het bedrijf. Gemaakte gegevens (berekeningen, bestellingen, klanten) horen bij het bedrijf, niet bij wie ze maakte: ze blijven staan als die persoon wordt verwijderd.

### Iemand uitnodigen

*Instellingen → Gebruikers → Iemand uitnodigen* (alleen beheerders). Vul eventueel een naam in als voorstel en kies *Maak link*. De app toont de link **één keer**, met een knop *Kopieer*; stuur hem via chat, mail of in het echt.

- De gast opent de link, kiest een naam (het voorstel mag worden aangepast) en kiest zelf een **passkey** of een **wachtwoord**. Zo weet de beheerder nooit iemands wachtwoord, en hoeft hij er ook nooit een door te geven. In beide gevallen krijgt de gast 8 herstelcodes; tweestapsverificatie met een authenticator-app zet de gast daarna zelf aan, onder *Wachtwoord en tweestapsverificatie*. Werkt een passkey niet op het adres dat de gast gebruikt, dan staat het wachtwoord al open.
- De link werkt **één keer** en vervalt na **7 dagen**; een openstaande uitnodiging trek je in onder *Openstaande uitnodigingen*. Een onbekende, verlopen of al gebruikte link geeft altijd dezelfde melding. Een naam die in een openstaande uitnodiging staat is gereserveerd. Er kunnen hooguit 50 gebruikers zijn (openstaande uitnodigingen voor nieuwe mensen tellen mee) en 50 openstaande uitnodigingen.
- De link is `https://<adres>/#invite=<token>`. Het token staat achter de `#`, dus het gaat nooit mee naar een server, proxy of `Referer`; de pagina stuurt het in een kop (`X-Invite-Token`) terug, en de server bewaart alleen de SHA-256 ervan. Na gebruik verdwijnt het uit de adresbalk. Het adres in de link is het adres waarop de beheerder op dat moment is ingelogd, als dat in `RP_ORIGINS` staat (anders het eerste adres daar), nooit het adres dat een proxy achter de schermen gebruikt. Is `RP_ORIGINS` leeg, dan is het het adres waarop de beheerder de app opende. Een passkey werkt alleen op een adres uit `RP_ORIGINS` (leeg: het adres waarop hij gemaakt is).
- Een uitnodiging is geen sessie: wie alleen de link heeft, kan niets in de app. En: er verandert niets zolang de gast niet klaar is. Opent iemand de link en loopt weg, dan is er niets aangemaakt of veranderd.

### Inloggen met meer dan één persoon

Met passkeys verandert er niets: de browser vindt de passkey zelf. Is **wachtwoord-login** aan, dan vraagt het inlogscherm zodra er meer dan één persoon is ook om je **naam** (hoofdletters maken niet uit), want elk heeft een eigen wachtwoord, authenticator, back-upcodes en blokkade na 5 mislukte pogingen. Met één persoon blijft de naam weg. Namen zijn uniek, ook zonder hoofdletters.

### Opnieuw inloggen (de inloglink)

Is iemands telefoon met de passkey weg, of is het wachtwoord vergeten, dan maakt een beheerder onder *Gebruikers* **Nieuwe inloglink** voor die persoon. Dezelfde soort link, dezelfde regels (één keer, 7 dagen, alleen de hash bewaard), met twee verschillen: de naam staat vast, en wat de persoon nu heeft om in te loggen (passkeys, herstelcodes, wachtwoord, authenticator, back-upcodes, meldingsaanmeldingen) blijft werken **tot het moment dat de nieuwe is ingesteld**. Dan worden de oude gewist en eindigen alle oude sessies op alle apparaten. Er is hooguit één inloglink per persoon; een nieuwe vervangt de oude. De eigenaar kan geen inloglink krijgen: zijn weg terug zijn de herstelcodes (bewaar ze goed), zodat één klik een installatie nooit van zijn beheerder berooft.

### Beheerder maken

Een beheerder kan een gewone gebruiker **beheerder maken** (*Maak beheerder* in de lijst) en dat ook weer terugdraaien (*Maak gewone gebruiker*). Een beheerder mag daarna alles, behalve de eigenaar aanraken; je kunt je eigen rol niet wijzigen. Beheerder maken geeft iemand alle rechten, dus de app vraagt dan om een **verse bevestiging** door degene die het doet, voor precies die persoon: een passkey, of (als wachtwoord-login aan staat) wachtwoord plus een code. Dezelfde bevestiging geldt voor een inloglink voor een andere beheerder. Gewone gebruiker maken, een gewone gebruiker verwijderen en een inloglink voor een gewone gebruiker vragen er niet om. Een rol geldt direct: een lopende sessie wint of verliest de rechten bij het eerstvolgende verzoek.

### Een gebruiker verwijderen

*Verwijderen* (prullenbak) wist de persoon en alles wat aan haar of hem hangt in één keer: passkeys, herstelcodes, wachtwoord en authenticator, meldingsaanmeldingen, een openstaande inloglink. De sessie eindigt direct. De eigenaar en jezelf kun je niet verwijderen.

### Gedeeld of persoonlijk

Per persoon blijven: taal, thema en accentkleur, de balk onderaan, in- of uitklappen van het menu, het verbergen van kostprijzen, de schakelaar *Zakelijk*, stille uren, en of je een melding over een nieuwe versie wilt. Gedeeld door iedereen (en alleen door een beheerder te wijzigen): `business` (bedrijfsgegevens, factuurnummerformaat, betaal-QR), `vat_pct`, `price_rounding`, `low_stock` en `label_templates` (de labelsjablonen). Ze staan in de tabel `shared_preferences`; bij het bijwerken naar deze versie verhuist wat de eigenaar tot nu toe had ingevuld daarheen. Een back-up bevat beide samen onder `preferences`, zoals altijd, en een oudere back-up herstelt dus gewoon.

### Back-up, fabrieksinstellingen en de database

- Een **back-up** bevat geen gebruikers, uitnodigingen of inloggegevens (zie *Back-up in de app*). Een herstel verandert niemands toegang: het zet de gegevens terug (en de bedrijfsinstellingen voor iedereen, plus de eigen voorkeuren van de beheerder die herstelt). Op een lege installatie begin je dus als eigenaar en nodig je de anderen opnieuw uit.
- **Fabrieksinstellingen** wist ook alle andere gebruikers en uitnodigingen (zie *Fabrieksinstellingen*). Het mag elke beheerder, na het getypte woord en een verse bevestiging.
- Database: `users.role` (`admin` of `user`), `users.is_owner` (hooguit één, altijd beheerder), `users.session_epoch`, de tabellen `invitations` en `shared_preferences` (migratie `0024`). Elke tabel met een `user_id` verwijst met `ON DELETE CASCADE` naar `users`; `test_users.py` controleert dat een nieuwe tabel dat ook doet.
- **Nieuwe instellingen in `.env` of `docker-compose.yml`: geen.** Een bestaande installatie werkt zonder ingreep door; de bestaande gebruiker wordt eigenaar en beheerder en bestaande sessies blijven geldig.

## Overzichten: tegels of lijst, zoeken, filteren, sorteren

Elk overzicht (*3D Modellen*, *Bestellingen*, *Klanten*, *Filament*, *Verpakking*, *Onderdelen*, *Accessoires*, *Printers*, *Energie*) heeft dezelfde balk en werkt hetzelfde:

- **Zoeken terwijl je typt**: elk woord moet voorkomen, hoofdletters en accenten tellen niet mee, *Esc* wist het veld. Bij *Filament* staat er een knop naast om een barcode te scannen.
- **Filteren**: de knop *Filteren* opent de keuzelijsten (bij filament soort, merk en type; bij klanten de plaats en de herkomst; bij 3D-modellen waar ze gepubliceerd zijn en of ze een verkoopitem hebben). Elke keuze beperkt wat de volgende aanbiedt, en *Wis filters* zet alles terug. Bij *Bestellingen* staat de status als een rij knoppen met het aantal erbij, en kun je filteren op **klant** (de keuzelijst biedt de klanten die bestellingen hebben, met hun klantnummer erbij, want twee klanten kunnen dezelfde naam hebben). Bij een klant is het aantal bestellingen een link naar precies die bestellingen (`#/bestellingen/klant/<id>`).
- **Selecteren**: de knop *Selecteren* (waar een overzicht iets in één keer kan doen, nu bij *Bestellingen*) zet een keuzevakje voor elke regel of tegel; een klik ergens op de regel kiest haar ook, en de koppelingen en knoppen op de regel doen dan even niets. *Alles selecteren* kiest alles wat je ziet (en kan gekozen worden), *Selectie wissen* laat alles los (op een telefoon doet *Klaar* dat), *Klaar* verlaat het kiezen. Een regel die een zoekopdracht of filter verbergt, is niet meer gekozen, zodat een bewerking nooit iets raakt wat je niet ziet. De balk met de bewerkingen staat onderaan in beeld.
- **Sorteren**: kies waarop in de keuzelijst en draai de volgorde om met de pijl ernaast. In de lijstweergave sorteert een klik op een kolomkop, en een tweede klik draait om.
- **Tegels of lijst**: de schakelaar rechts. In de lijst opent een klik op een regel het model, de bestelling of de klant; de status van een bestelling zet je er zonder haar te openen. Op een smal scherm vallen de minder belangrijke kolommen weg en veeg je de rest opzij.

Weergave, volgorde en groepering onthoudt de **browser** per overzicht (dus per apparaat: een telefoon mag tegels tonen terwijl de computer een lijst toont); wat je zoekt en filtert geldt tot je de pagina verlaat. Blijft er niets over, dan zegt het overzicht dat en biedt het *Wis filters* aan.

De code staat op één plek, `frontend/js/listview.js`; een pagina zegt alleen wat haar regels en kolommen zijn.

## Verkoopitem: een 3D-model te koop zetten

Onderaan een opgeslagen 3D-model staat het blok *Verkoopitem*. Daarin leg je vast waarmee je het model te koop zet; per model is er één. Je slaat het op met
dezelfde knop *Opslaan* als het model. Laat je het blok leeg, dan is het model niet te koop.

- **Titel en tekst** van de advertentie (titel hooguit 80 tekens, tekst hooguit 4000). *Vul in vanuit de productteksten* neemt de naam van het model en de
  teksten van de productafbeeldingen over als begin; daarna zijn ze van jou.
- **Vraagprijs** (incl. btw): die typ je zelf. De berekening geeft er een **advies** naast (de verkoopprijs incl. btw) en waarschuwt als je onder de kostprijs zit,
  maar verandert je vraagprijs nooit: een advertentie zegt wat je met de buitenwereld hebt afgesproken, ook als het filament morgen duurder is.
- **EAN** (optioneel): de streepjescode van het product, 8, 12, 13 of 14 cijfers. Het laatste cijfer is het controlecijfer; een typefout wordt geweigerd.
  Marktplaats vraagt er geen, Bol.com wel.
- **Foto's**, hooguit 12, in de volgorde waarin ze getoond worden; de eerste is de hoofdfoto. Voeg eigen foto's toe (JPEG, PNG of WebP, hooguit 8 MB per foto) of neem er een over
  *uit de productafbeeldingen* van het model. Een overgenomen foto is een **kopie**: maak je de productafbeelding opnieuw, dan blijft de foto in je verkoopitem
  zoals hij was. Elke foto wordt opnieuw opgeslagen als JPEG zonder de gegevens van de camera (ook geen locatie).
- **Advertentie plaatsen**: *Kopieer de titel*, *Kopieer de tekst* en *Download foto's* (één ZIP-bestand, `foto-01.jpg`, `foto-02.jpg`… in jouw volgorde) zetten
  alles klaar; *Marktplaats openen* opent het scherm waar je een advertentie plaatst. Plakken en uploaden doe je daar zelf: Marktplaats heeft voor particulieren
  geen koppeling. Zet daarna het adres van je advertentie bij *Links* (bovenaan het model), dan zie je in het overzicht waar het model staat.
- **Niet meer te koop** verwijdert het verkoopitem en zijn foto's. Het model, de berekening en de productafbeeldingen blijven.

In het overzicht *3D Modellen* staat bij een model met een verkoopitem *te koop voor € …*, de lijst heeft de kolom *Te koop* (waarop je sorteert), en onder
*Filteren* kies je *Met verkoopitem* of *Zonder verkoopitem*. Verkoopitems en hun foto's zitten in de back-up. Een andere applicatie leest ze met een
API-sleutel onder `/api/v1/items` (zie *Koppelingen*); een kant-en-klare koppeling met Bol.com is er nog niet.

## Talen (Nederlands en Engels)

De app spreekt Nederlands en Engels. De taal van de browser is de standaard (een onbekende taal wordt Engels); met de vlag
in het menu (op een telefoon: *Meer*) wissel je met één klik: de vlag toont de taal waar een klik naartoe gaat (met Nederlands op het scherm dus de Engelse). Onder *Instellingen → Weergave* staan beide vlaggen, met de gekozen taal gemarkeerd. Die keuze wordt bij je account in de
database bewaard, dus ze geldt op al je apparaten; op de inlogschermen onthoudt de browser ze. Alle teksten staan in
taalbestanden en niet in de code: `frontend/lang/nl.json` en `en.json` voor de schermen, `backend/app/lang/nl.json` en
`en.json` voor wat de server meldt (foutmeldingen, de testmelding en "nieuwe versie"-melding). De server kiest de taal uit de
`X-Lang`-kop van de app, anders uit je bewaarde keuze, anders uit `Accept-Language`, anders Nederlands. Een taal toevoegen
is: een bestand per map toevoegen, de taal in `LANGUAGES` (`frontend/js/i18n.js`) en `LANGUAGES` (`backend/app/i18n.py`) zetten
en een vlag in `frontend/js/langswitch.js` tekenen. `backend/tests/test_i18n.py` bewaakt dat beide bestanden dezelfde sleutels
en `{plaatshouders}` hebben, dat elke gebruikte sleutel bestaat en dat er geen Nederlandse zin in de schermcode is blijven staan.
Bewaarde gegevens (een passkeynaam, een regelomschrijving in een berekening) blijven in de taal waarin je ze maakte, en het
bestand `manifest.webmanifest` (naam van de snelkoppelingen) is niet vertaald.

**Pop-ups.** Elke pop-up past op het scherm (de inhoud scrolt, het kruisje rechtsboven blijft staan) en sluit met het kruisje,
Escape of Annuleren. Zou je daarmee iets kwijtraken (een half ingevuld formulier, een niet afgemaakte wachtwoord-installatie,
back-upcodes die je nog niet bewaard hebt), dan vraagt de app eerst om bevestiging.

## Instellingen

De onderdelen van *Instellingen* staan in het **menu links, onder *Instellingen***, gegroepeerd (*Persoonlijk*, *Gegevens*, *Beheer*): ze klappen uit zodra je in de instellingen bent, zodat er één menu is. Is dat menu er niet (een telefoon) of is het ingeklapt, dan toont de pagina de onderdelen zelf: op een telefoon als een rij om te vegen, naast het ingeklapte menu als een kolom. Elk onderdeel heeft een eigen adres (`#/instellingen/<onderdeel>`):

| Onderdeel | Bevat |
|---|---|
| **Algemeen** | kostprijs en marge blurren, de schakelaar **Zakelijk**, app installeren |
| **Weergave** | taal, thema, accentkleur |
| **Beveiliging** | passkeys en herstelcodes, wachtwoord en tweestapsverificatie |
| **Zakelijk** | btw, bedrijfsgegevens, factuursjabloon; alleen zichtbaar voor beheerders, en als de schakelaar *Zakelijk* onder *Algemeen* aan staat (de voorkeur `business_mode`, per account) |
| **Labels** | alleen beheerders (groep *Gegevens*, ook zonder de schakelaar *Zakelijk*): de labelsjablonen voor een bestelling, met vel, opmaak en de velden die op het label komen; zie *Bestellingen en facturen* |
| **Filamenten** | de filamentbibliotheek: specificaties van filamenten, een Bambu Lab-factuur inlezen, JSON-export en -import en synchroniseren met GitHub; zie *Filamentbibliotheek* |
| **Notificaties** | meldingen (dit apparaat, testmelding, verbindingscontrole, apparatenlijst) en stille uren; *nieuwe versie* en de drempels voor *filament bijna op* alleen voor beheerders |
| **Koppelingen** | alleen beheerders: de koppelingen met [Spoolman](#spoolman-optioneel) en [HaspelSync](#haspelsync-optioneel), API-sleutels waarmee een andere applicatie bestellingen en facturen leest, en webhooks die een seintje geven als er iets gebeurt (zie *Koppelingen: API-sleutels en webhooks*); elke koppeling klapt dicht en toont dan of hij actief is |
| **Gebruikers** | alleen beheerders: wie mag inloggen, uitnodigen, nieuwe inloglink, beheerder maken, verwijderen; zie *Gebruikers en rollen* |
| **AI-afbeeldingen** | alleen beheerders, en alleen als `AI_IMAGES_ENABLED=TRUE`: de OpenAI-sleutel, de kosten (tokens en euro's per set) met de prijzen en de koers, en het logboek |
| **Back-up** | alleen beheerders: back-up en herstel, de automatische back-ups en de lijst van back-ups op de server (zie *Back-up in de app*) |
| **Systeem** | alleen beheerders: de gezondheid van de database en de actieve koppeling ermee (zie *Instellingen → Beheer → Systeem*), en onder *Opruimen* terug naar fabrieksinstellingen (zie *Fabrieksinstellingen*) |
| **Over** | alleen beheerders: een samenvatting (versie, database, laatste back-up, updates), de updatecontrole (zie *Meldingen en updates*) en wat er draait (zie *Instellingen → Beheer → Over*) |

Het menu links is gegroepeerd (*Verkoop*, *Voorraad*, *Productie*), met *Instellingen* onderaan. Daaronder staan de knop voor **licht of donker** (de maan of de zon: wat je krijgt als je klikt; *Systeem* kies je onder *Instellingen → Weergave*) en de taalvlag; *Uitloggen* staat daar los onder. Het menu klap je in en uit met de knop **bovenaan**, naast de naam (op een telefoon staan thema en taal bovenaan *Meer*, *Uitloggen* onderaan). *Zakelijk* verbergt alleen dat onderdeel van de instellingen; het menu
*Bestellingen* blijft gewoon zichtbaar. Een onderdeel dat niet getoond wordt (bijvoorbeeld *Zakelijk* terwijl het uit staat) valt terug op
*Algemeen*.

## Koppelingen: API-sleutels en webhooks

*Instellingen → Beheer → Koppelingen* (alleen beheerders). Op deze pagina staan alle koppelingen met andere applicaties, elk als kaart.

**Bron van je filament en printers.** Bovenaan kies je waar de app je rollen, wat erop zit en wat je printers doen vandaan haalt: **Spoolman en HaspelSync** ([Spoolman](#spoolman-optioneel) voor de rollen, [HaspelSync](#haspelsync-optioneel)
voor het live overzicht) of de **Bambu Lab-cloud** (de [Filament Manager van Bambu Lab](#bambu-lab-filament-manager-optioneel), voor beide). Er is één bron tegelijk in gebruik, en daaronder staan alleen de kaarten van die bron; de andere zijn verborgen en worden
nergens gebruikt (ook niet op *Filament*, *Printers* of in een 3D Model). **Er wordt niets weggegooid**: adressen, de sleutel van HaspelSync en je aanmelding bij Bambu Lab blijven bewaard, dus terugwisselen is één keuze. Heeft nog niemand gekozen, dan neemt de app
de bron die bij je instellingen past: Spoolman en HaspelSync als er een Spoolman-adres is, anders de Bambu Lab-cloud als je daar bent aangemeld, anders Spoolman en HaspelSync. De keuze staat niet in een back-up (net als de adressen) en alleen een beheerder kan haar wijzigen.

Daaronder staan de API-sleutels en de webhooks.

**Elke kaart klapt dicht, en dicht zie je nog hoe het ervoor staat.** Naast de titel staat de toestand van de koppeling: **Actief** (groen), **Niet verbonden** (rood: er is een koppeling ingesteld, maar de andere kant antwoordt niet of weigert)
of **Niet geconfigureerd** (grijs), met kort erachter wat erbij hoort (een adres, het aantal printers, sleutels of webhooks). Bij Spoolman en HaspelSync vraagt de pagina dat telkens opnieuw aan de andere kant (zolang dat duurt, staat er *Controleren…*);
bij *Niet verbonden* staat de reden in de opengeklapte kaart. Bij de API-sleutels is het *Niet geconfigureerd* zolang er geen sleutel is; bij de webhooks is het *Niet verbonden* zodra een adres is uitgezet omdat het bleef mislukken (of weg is),
of zijn sleutel niet meer te lezen is, en *Niet geconfigureerd* zolang er geen werkend adres is. Wat je open- of dichtklapt wordt in deze browser onthouden; een eerste bezoek toont alles dicht.

Hiermee kan een andere applicatie (je boekhouding of finance-app, een eigen script) bestellingen en
facturen uit deze app lezen, en geeft deze app een seintje als er iets gebeurt. Er is nog geen kant-en-klare koppeling met een verkoopkanaal of boekhoudpakket:
dit is de basis waar zo'n koppeling op aansluit.

### API-sleutels en de API (`/api/v1`)

- **Een sleutel maken** vraagt een verse bevestiging (passkey, of wachtwoord plus code). De sleutel (`ppk_…`) zie je **één keer**; de server bewaart alleen de SHA-256
  ervan. *Intrekken* werkt direct. Er kunnen hooguit 20 sleutels zijn. De lijst toont de eerste tekens, wanneer hij gemaakt is en wanneer hij voor het laatst gebruikt is.
- **Meesturen**: `Authorization: Bearer ppk_…`. Een sleutel werkt **alleen** onder `/api/v1` en kan alleen lezen; op de rest van de app (ook alles voor beheerders)
  wordt hij geweigerd. Andersom werkt een ingelogde browser niet op `/api/v1`. Een sleutel is van niemand persoonlijk: hij blijft werken als degene die hem maakte vertrekt.
- **Wat erin zit**: wat op een factuur staat, en wat je te koop zet (je verkoopitems met hun foto's). **Kostprijzen, marges en interne notities zitten er niet in.**

| Adres | Geeft |
|---|---|
| `GET /api/v1` | of de sleutel werkt: naam, API-versie (`1`), versie van de app, naam van de sleutel |
| `GET /api/v1/orders` | bestellingen, oudste wijziging eerst. Filters: `status` (`nieuw`, `wacht_op_betaling`, `in_behandeling`, `verwerkt`, `verstuurd`, `afgehandeld`, `geannuleerd`), `invoiced=true|false`, `updated_since=2026-11-11T08:00:00Z`. Pagina's: `limit` (1 t/m 200, standaard 100) en `cursor` (de `next_cursor` van de vorige pagina; `null` = er is niet meer) |
| `GET /api/v1/orders/<id>` | één bestelling: `number`, `status`, `order_date`, `delivery_date`, `subject`, `customer` (id, klantnummer, naam, adres, e-mail, telefoon), `invoice` (`number`, `date`, `has_pdf`; `null` zolang er geen factuur is), `lines` (omschrijving, aantal, `unit_price` incl. btw, `vat_pct`, `optional`, `total`, `net`, `vat`) en `totals` (`excl`, `vat`, `incl`, en per btw-tarief `by_vat_rate`) |
| `GET /api/v1/orders/<id>/invoice` | de factuur als PDF, zoals hij gemaakt is (404 als er geen is). Een factuur *maken* doe je in de app |
| `GET /api/v1/customers`, `GET /api/v1/customers/<id>` | klanten (zonder notities, herkomst en Marktplaats-links: die zijn alleen voor jezelf), met dezelfde `updated_since`, `limit` en `cursor` |
| `GET /api/v1/items`, `GET /api/v1/items/<id>` | wat er te koop is (de verkoopitems), oudste wijziging eerst, met dezelfde `updated_since`, `limit` en `cursor`. Per item: `id` (dat van het 3D-model), `number`, `title`, `description`, `price` (de vraagprijs incl. btw; `null` zolang die niet is ingevuld), `vat_pct`, `ean` (`null` als er geen is), `photos` (`id`, `width`, `height`, `url`), `links` (waar het al te koop staat: `kind`, `label`, `url`) en `updated_at`. Een model zonder verkoopitem bestaat hier niet (404) |
| `GET /api/v1/items/<id>/photos/<foto-id>` | één foto als JPEG, het adres uit `photos[].url` |

Bedragen zijn tekst met twee decimalen (`"180.90"`), tijden zijn UTC. Een fout is `{"error": "<zin in de taal van het verzoek>", "code": "<vaste sleutel>"}`; reken in code op
`code`, niet op de zin. **Limieten**: 300 verzoeken per minuut per sleutel (per web-worker; `429` met `Retry-After: 60`), en een adres dat steeds onbekende sleutels aanbiedt
wordt na 20 pogingen in een kwartier afgeremd. De versie staat in het pad: een veld erbij is geen nieuwe versie, een veld weg of anders wel, en dan blijft `/api/v1` bestaan
zolang iets het nog gebruikt. De API van de schermen zelf (`/api/orders` en dergelijke) is hier geen onderdeel van en verandert met de schermen mee.

### Webhooks

- **Toevoegen** (met verse bevestiging): het adres van de ontvanger, een naam en waarover je een bericht wilt. Het adres begint met `https://`, of `http://` binnen je eigen
  netwerk; adressen in het eigen netwerk mogen (je andere applicaties staan daar vaak), alleen link-local-, multicast- en lege adressen worden geweigerd, ook als een naam
  daar op het moment van versturen naar wijst. Het adres ligt daarna vast; een ander adres is een nieuwe webhook. Hooguit 10 webhooks.
- **Gebeurtenissen**: `invoice.created` (factuur gemaakt), `invoice.updated` (dezelfde factuur opnieuw gemaakt), `order.created`, `order.updated`, `order.status_changed`
  (met `previous_status`) en `order.deleted`. Een herstel uit een back-up en de fabrieksinstellingen geven geen berichten per bestelling.
- **Het bericht** is klein: `{"type": "invoice.created", "timestamp": "2026-11-12T09:00:00Z", "data": {"order_id": "…", "order_number": 12, "status": "nieuw",
  "invoice_number": "2026-0007", "invoice_date": "2026-11-12", "total": "180.90", "url": "/api/v1/orders/<id>"}}`. Er staan geen klantgegevens en geen regels in;
  de ontvanger haalt die op met een API-sleutel via `url`.
- **Ondertekend** volgens [Standard Webhooks](https://www.standardwebhooks.com/): de headers `webhook-id`, `webhook-timestamp` en `webhook-signature`. De **ondertekensleutel**
  (`whsec_…`) zie je één keer, bij het toevoegen of bij *Nieuwe sleutel*. De ontvanger controleert elk bericht ermee, bijvoorbeeld in Python met het pakket `standardwebhooks`:
  `Webhook(sleutel).verify(ruwe_body, headers)` (dat weigert ook een bericht dat ouder is dan vijf minuten). Controleer op de **ruwe** bytes, niet op opnieuw opgemaakte JSON.
- **Afleveren**: binnen ongeveer 15 seconden na de gebeurtenis (zo vaak wordt er gekeken). Elk antwoord `2xx` binnen 10 seconden telt als aangekomen;
  antwoord dus snel en doe het werk daarna. Lukt het niet, dan volgt een nieuwe poging na ongeveer 1, 5 en 15 minuten, 1, 3, 6, 12 en 24 uur (samen ruim twee dagen), steeds met
  **hetzelfde bericht en hetzelfde `webhook-id`**. Een bericht kan dus vaker aankomen (*minstens één keer*): laat de ontvanger een `webhook-id` dat hij al zag overslaan.
  Volgorde is niet gegarandeerd; lees bij twijfel de bestelling opnieuw via de API. Doorverwijzingen worden niet gevolgd.
- **Afleverlog** per webhook: de laatste 50 berichten met hun toestand (*Wacht*, *Aangekomen*, *Mislukt*), het aantal pogingen en de reden. Een mislukt bericht stuur je
  met *Opnieuw sturen* nog eens. Berichten die aankwamen of opgegeven zijn, verdwijnen na 30 dagen uit het log. *Testbericht sturen* stuurt direct een `ping` en zegt of
  die aankwam; van het antwoord van de ontvanger wordt alleen de status bewaard, nooit de inhoud.
- **Uitgezet**: een webhook die drie dagen lang niets aanneemt, of `410 Gone` antwoordt, wordt uitgezet (dat staat erbij). Zet je hem weer aan, dan gaat wat nog wachtte alsnog weg.
  Voor een webhook die uit staat wordt niets klaargezet.
- **`SESSION_SECRET` veranderd?** Dan is de ondertekensleutel niet meer te lezen: de webhook meldt dat en verstuurt niets tot je met *Nieuwe sleutel* een nieuwe maakt (en die
  bij de ontvanger zet). API-sleutels blijven gewoon werken.

Sleutels, webhook-adressen en het afleverlog zitten **niet in een back-up** (het zijn inloggegevens en ze beschrijven één netwerk) en een herstel laat ze staan; de
fabrieksinstellingen halen ze weg.

## AI-apps: Claude, ChatGPT en Copilot koppelen (MCP)

De app is zelf een MCP-server. Koppel je Claude, ChatGPT of Copilot, dan kun je daar een ontwerp laten maken en als STL, 3MF of G-code in de app zetten, er een
3D-model met prijs van maken, marges en de verkoopadvertentie invullen, klanten en bestellingen aanmaken en aanpassen, en vragen wat er op voorraad is, wat de printer
doet en welk filament er in de AMS zit. Printerstatus en AMS komen uit je live-koppeling (HaspelSync of de Bambu-cloud).

**Koppelen.** Open *Instellingen → AI-apps*. Daar staan het adres (`https://jouw-app/mcp`) en de stappen per AI-app. Je logt in op deze app en kiest *Toestaan*.
Iedere gebruiker koppelt zijn eigen AI-app; die heeft nooit meer rechten dan jij. Onder *Gekoppelde apps* trek je de toegang weer in.

**Voorwaarden.** Claude, ChatGPT en Copilot Studio werken vanaf het internet en hebben dus een openbaar **https**-adres nodig. Claude Code, VS Code en Copilot CLI op je
eigen computer werken ook met een adres in je thuisnetwerk. Staat er een reverse proxy voor, geef dan ook `/mcp`, `/mcp-upload/`, `/oauth/` en `/.well-known/` door,
met de `Authorization`-header. De GitHub Copilot-cloudagent op github.com ondersteunt geen inloggen met OAuth en kan niet koppelen.

**Beheerder.** Zet de server aan of uit (standaard aan), vul zo nodig het openbare adres in, en maak voor een AI-app die zichzelf niet kan aanmelden (Copilot Studio,
handmatige instelling) een client-id en geheim.

**Wat niet kan.** Verwijderen, facturen maken en gebruikers, back-ups of instellingen wijzigen. Een advertentie wordt in de app klaargezet; plaatsen op Marktplaats doe
je zelf.

**Bestanden.** Een klein bestand gaat direct mee; voor een groot bestand maakt de AI-app een uploadlink (30 minuten geldig, voor één bestand) die je in de browser opent.
Een los `.gcode`-bestand wordt bewaard als `.gcode.3mf`. Koppelingen zitten niet in een back-up: na een herstel of fabrieksreset koppel je opnieuw.

## AI-afbeeldingen (optioneel)

Uit een foto van een print laat de app met OpenAI **GPT Image** een paar realistische productafbeeldingen maken (geen 3D-render), om bij de
berekening te bewaren of als foto voor een webshop of marktplaats te downloaden. De functie bestaat alleen als `AI_IMAGES_ENABLED=TRUE` in
`.env` staat (daarna `docker compose up -d`): zonder die waarde geven de routes `/api/ai-images/…` en `/api/projects/<id>/images…` een 404 en
zie je in de app niets. De server beslist, niet de browser.

1. **API-sleutel**: *Instellingen → AI-afbeeldingen*. Maak een sleutel op platform.openai.com (het account moet bij het afbeeldingsmodel kunnen
   en tegoed hebben). De sleutel wordt versleuteld in de database bewaard (met een sleutel afgeleid van `SESSION_SECRET`) en nooit meer getoond,
   alleen de laatste vier tekens. Wijzig je `SESSION_SECRET`, dan is de sleutel niet meer leesbaar en voer je hem opnieuw in. *Verbinding testen*
   controleert sleutel en model. Het model (standaard `gpt-image-2`) en de kwaliteit (laag/gemiddeld/hoog; hoger kost meer) zijn instelbaar.
2. **Omschrijving**: elke berekening heeft een veld *Omschrijving van het object* (bijvoorbeeld “plantenbak voor op een vensterbank”). Daarmee kiest het
   model een passende achtergrond. Dit veld staat altijd in de berekening, ook als de functie uit staat, en zit in de back-up.
3. **Maken**: open een opgeslagen berekening, kaart *Productafbeeldingen*. De afbeeldingen worden gemaakt van een **foto van het object**, van een **beeld
   van het 3D-model**, of van allebei (dan gaat de foto mee voor kleur en materiaal, het model voor de exacte vorm):

   - *Foto's*: upload een of meer foto's (JPEG, PNG of WebP, maximaal 8 MB per foto; ze worden opnieuw opgeslagen en tot 2048 px verkleind, zonder
     metadata). Elke foto komt erbij, hooguit tien; een nieuwe foto vervangt de vorige niet.
   - *Meesturen*: onder elke foto en elk beeld van het model staat een vinkje *Meesturen*. Wat aangevinkt is gaat naar het AI-model: standaard alleen de
     eerste afbeelding, hooguit zes. Meer afbeeldingen geven het model meer houvast over de vorm, en maken elke aanvraag groter.
   - *3D-model*: heeft de berekening 3D-modellen (of, als die er niet zijn, een STL of 3MF als bestand voor de filamentberekening), dan toont *3D-model laden*
     het model in de browser. Met meerdere modellen kies je welk onderdeel je ziet; heeft een projectbestand meerdere platen, dan kies je *Alle platen* of
     één plaat. Elk beeld dat je opslaat komt erbij (hooguit tien): draai het model en sla opnieuw op voor een ander aanzicht. De beelden die je aanvinkt gaan samen met de aangevinkte foto's naar het
     model, dat ze als de onderdelen of de kanten van één object behandelt. Onder elke afbeelding, ook de foto en de beelden van het model, staan drie
     iconen: downloaden, als omslag van het 3D Model kiezen (de ster) en verwijderen (de rode prullenbak). De kaart *Productafbeeldingen* staat
     standaard dichtgeklapt; de knop *3D-model bekijken* bij het printbestand klapt haar open en laadt het model meteen. Sleep om het model helemaal rond te draaien, in elke richting (ook over de kop); met *Verplaatsen*, Shift of de rechtermuisknop verschuif je het in beeld, met *Kantelen* draai je het om de kijkas, *Aanzicht* zet het recht op een kant (voor, achter, links, rechts, boven, onder) en *Beginstand* zet alles terug. Met twee vingers zoom, kantel en verschuif je tegelijk; de pijltjestoetsen draaien, met Shift verschuiven ze, Q en E kantelen. Zoom verder met de schuif en kies *Beeld opslaan bij deze berekening*. Het model krijgt de kleuren uit het 3D-bestand als die erin staan: de materialen van een 3MF, of bij een project uit Bambu Studio of OrcaSlicer de filamentkleur per object en onderdeel, en de kleuren die in de slicer op het model zijn geschilderd (per driehoek de kleur die het grootste deel bedekt; een STL kent geen kleur). Wat het bestand geen kleur geeft, krijgt die van de eerste filamentrol. Kies je bij *Kleur van het item* een eigen kleur, dan krijgt het hele model die kleur.
     Het beeld staat daarna naast de foto en is net als de foto te verwijderen of te vervangen door een nieuw beeld. De server leest het model uit het
     bestand; een model met meer dan 400.000 driehoeken is te gedetailleerd om te tonen, en een gesliced 3MF (`.gcode.3mf`) bevat alleen de printopdracht en dus geen
     model om te draaien: koppel daarvoor het projectbestand (`.3mf`) uit de slicer. Zo'n gesliced bestand bevat meestal wel de afbeelding die de slicer van
     de printplaat maakte, in de kleuren van het filament; de app toont die dan en je kunt haar met één klik als beeld van het model opslaan. De weergave vraagt WebGL van de browser.

   Kies daarna **waar de afbeeldingen voor zijn**; zonder keuze wordt er niets gemaakt.
   Per keuze worden vier afbeeldingen gemaakt, een voor een:

   | Keuze | De vier afbeeldingen |
   |---|---|
   | *Marktplaatsverkoop* | liggend 3:2, studio, detail van dichtbij, vierkant; een eerlijke, heldere foto zoals een verkoper die thuis maakt |
   | *Reclame op sociale media* | vier keer vierkant 1:1 (omgeving, in gebruik, detail, studio), zodat ze samen een carrousel vormen |
   | *Productafbeeldingen voor een webshop* | studio, vierkant, detail van dichtbij, liggend 3:2; strak en gelijkmatig belicht |

   **Kleur van het item**: standaard blijft het item zoals op de foto of in het 3D-bestand. Kies *Eigen kleur kiezen* en een kleur, dan krijgt het item die kleur op de
   afbeeldingen (ook als de foto een andere kleur laat zien) en in de 3D-weergave. De kleur wordt bij de berekening bewaard. Onder de kleurkiezer staan de
   **kleuren uit de print** als ronde knoppen (*Kleuren uit de print*): de kleur van elke filamentregel van de berekening, en daarna die van de filamenten in het
   printbestand die nog geen regel hebben (kleuren die bijna hetzelfde zijn komen één keer voor). Eén klik zet die kleur in het veld; het gekozen rondje heeft een ring.
   Wijzig je de filamentregels, dan staat de lijst er weer goed op zodra je met de muis of de vinger bij de kleuren komt.

   **Kleur van tekst en balken**: in hetzelfde vlak kies je de kleuren van de poster (zie *Teksten op de afbeelding* hieronder). *Automatisch, passend bij de foto*
   volgt de foto en de stijl van je keuze. Met *Eigen kleuren kiezen* stel je de kleur van de **tekst** in en die van de **balken en het label** (het accentstreepje
   boven de naam, de opsommingstekens en het label met de extra tekst); *Balken in de kleur van het item* neemt de kleur van het item over, zodat alles bij elkaar past.
   Onder de kleur van de **tekst** en die van de **balken en het label** staan dezelfde kleuren uit de print als ronde knoppen, om er met één klik een te kiezen.
   Ook met eigen kleuren blijft de poster leesbaar: de app kiest zelf of de tekst op een donkere of een lichte waas staat (en maakt die sterker als dat tegen de foto
   in gaat), en het label krijgt witte of donkere letters, wat het best leest op de gekozen kleur.

   **Vorm van het label met de extra tekst**: *Schuin label (rustig)* is de standaard. Wil je dat de extra tekst er meer uit springt, kies dan *Afgeronde knop*, *Lint*
   (met ingekeepte uiteinden), *Ster-sticker* (rond en gekarteld, naast de specs als daar ruimte is; een te lange tekst krijgt de afgeronde knop) of *Blok met harde
   schaduw*. Die vormen zijn groter en komen met een schaduw los van de foto. Naast deze keuzes staat een **voorbeeld** van de poster in de gekozen kleuren en vorm; het is
   getekend, geen echte afbeelding. Kleuren en vorm worden bij de berekening bewaard en zitten in de back-up.

   **Setting (extra aanwijzing)**: optioneel beschrijf je in je eigen woorden de omgeving waarin het item te zien moet zijn (bijvoorbeeld “op een houten
   bureau naast een laptop, in zacht ochtendlicht”). Dat komt boven op de *Omschrijving van het object* in de opdracht voor het model; de studiofoto houdt zijn
   neutrale achtergrond. Het wordt bij de berekening bewaard.

   **Standaardteksten**: onder *Setting (extra aanwijzing)*, *Productnaam*, *Korte specs* en *Extra tekst* staat een rij met een lijstje en twee knoppen. Typ een tekst
   die je vaker gebruikt en kies *Bewaar als standaardtekst* (het bladwijzer-icoon met plusje): hij komt in het lijstje van dat veld. In een andere berekening kies je hem
   daar weer uit *Standaardtekst kiezen…*, en het veld wordt ingevuld en bewaard alsof je hem hebt getypt. Het lijstje volgt het veld: staat er een standaardtekst in het
   veld, dan toont het lijstje die; met de prullenbak verwijder je die standaardtekst uit het lijstje (berekeningen die hem al gebruiken houden hun eigen tekst). Een
   standaardtekst voor *Korte specs* bevat alle regels in één keer. Dezelfde tekst wordt per veld maar één keer bewaard, en een veld heeft er hooguit 50. De
   standaardteksten zijn van het bedrijf, niet van één berekening of persoon: iedereen die afbeeldingen maakt ziet dezelfde lijstjes. Ze zitten in de back-up
   en gaan weg bij een fabrieksreset.

   **Teksten op de afbeelding**: *Productnaam*, *Korte specs* (een per regel, hooguit 5) en *Extra tekst*. Zijn alle drie ingevuld, dan wordt de **eerste**
   van de vier een reclameposter: de teksten liggen als overlay over de foto (geen vlak of kader, de foto loopt er zacht in over), met de naam als grote kop
   in een posterlettertype, de specs puntsgewijs eronder en de extra tekst op een label (standaard schuin; zie *Vorm van het label* hierboven). Elke keuze heeft een eigen lettertype en accentkleur
   (Marktplaats: Bebas Neue met oranje, sociale media: Anton met geel, webshop: DM Serif Display met blauw). Zonder eigen kleuren volgt de tekstkleur de foto: wit op een donkere of
   drukke foto, donker op een lichte (studio)foto, zodat de tekst leesbaar blijft. De andere drie blijven foto's zonder tekst. De app zet de teksten er zelf op
   (het model krijgt alleen de opdracht ruimte vrij te houden), dus ze staan er precies zoals getypt. Ontbreekt een van de drie velden, dan worden alle vier
   zonder tekst gemaakt. De schakelaar *Logo linksboven op de afbeelding* zet het logo van de factuur op alle vier; hij werkt alleen als *Zakelijk* aan staat
   (Instellingen → Algemeen) en er een logo is geüpload. De keuze en de teksten worden bij de berekening bewaard zodra je een veld verlaat, en zitten in de back-up.

   Kies *Afbeeldingen maken* (onderaan het blok *Foto's en 3D-beelden*, want de afbeeldingen worden van die foto's en beelden gemaakt; de knop wacht tot je een doel koos en terwijl er afbeeldingen worden gemaakt): de app vraagt eerst in een venster **welke afbeeldingen** je wilt. Elk van de vier staat er met een getekend voorbeeld (de vorm, de
   opzet, en bij de eerste de poster in jouw kleuren en labelvorm) en een vinkje; alleen wat aangevinkt is wordt gemaakt en betaald. Het venster zegt ook of er
   teksten en een logo op komen en dat elke afbeelding API-tegoed bij OpenAI kost; met *Annuleren* breek je daar nog af. Vink je de eerste uit, dan komt er geen poster. Verder begrenst de app het aantal per uur en bewaart er hooguit 12 per
   berekening. Per afbeelding kun je *Downloaden*, *Als omslag* gebruiken (verschijnt in de lijst met berekeningen, daar in de tegelweergave twee keer zo breed als in de tabel, en bovenaan het 3D model zelf) of verwijderen.

   **Twee delen, die je los van elkaar inklapt.** De kaart houdt uit elkaar wat de afbeeldingen **van** zijn en wat er **gemaakt** is: *Foto's en 3D-beelden* (wat je
   uploadde of van het 3D-model opsloeg, met het vinkje *Meesturen*) en *Gegenereerde afbeeldingen* (wat het AI-model maakte, bijvoorbeeld voor Marktplaats; het label
   onder een afbeelding zegt waarvoor). Het getal naast de titel is het aantal. Of een deel open of dicht staat, onthoudt de browser.
   **Groot bekijken.** Klik op een gegenereerde afbeelding: die opent groot in een venster. Met de pijltjes links en rechts (of de pijltjestoetsen op een toetsenbord)
   ga je naar de vorige of volgende gegenereerde afbeelding; op een telefoon of tablet veeg je naar links of rechts. Bovenin staat welke afbeelding het is, waarvoor ze
   is en de plek in de reeks (“2 van 8”). *Opslaan* in het venster bewaart de afbeelding die je ziet als bestand (jpg), net als *Downloaden* onder de afbeelding.
   Sluiten kan met het kruisje, Escape of een klik naast de afbeelding.
4. **Op de achtergrond**: het maken gebeurt op de server, niet in je browser. Een draaiende cirkel en grijze plekhouders in de vorm van de komende afbeelding laten de
   voortgang zien (“1 van 4 klaar”); je kunt de pagina verlaten of de browser sluiten, het maken gaat door. In de lijst met berekeningen staat intussen een
   *Afbeeldingen worden gemaakt*-label, en terug in de berekening zie je de voortgang of het resultaat. Per berekening loopt er één reeks tegelijk. Zakt de server
   er tussendoor uit (herstart), dan geeft de app een afbeelding die ruim vijf minuten niet verder kwam op als *onderbroken* en kun je het opnieuw proberen. Meldingen
   staan in de kaart zelf, onder het blok *Foto's en 3D-beelden* (ook als dat blok is ingeklapt), zodra ze er zijn (ook terwijl de rest nog gemaakt wordt): elke mislukte afbeelding met de reden en wat
   OpenAI erover zei, en waarschuwingen over wat is weggelaten (geen teksten omdat een veld leeg is, geen logo omdat Zakelijk uit staat of er geen logo is), met een
   knop naar het logboek. Een probleem met sleutel, tegoed of model stopt de rest van de reeks meteen; een time-out of
   inhoudsfilter niet.
5. **Logboek**: *Instellingen → AI-afbeeldingen* heeft onder de sleutel een *Logboek* met wat er gebeurde: foto geüpload, reeks in de wachtrij, afbeelding gestart en
   klaar (met de duur), een gewijzigde sleutel of gewijzigde instellingen, en elke fout met de melding en wat OpenAI zelf zei (bijvoorbeeld `HTTP 429
   insufficient_quota`). Stukjes die op een sleutel lijken worden eruit gehaald. De nieuwste regel staat bovenaan, het logboek ververst zichzelf, de laatste 500 regels blijven
   bewaard en het is leeg te maken. Het logboek en de voortgang zitten niet in de back-up.
6. **Kosten**: *Instellingen → AI-afbeeldingen* heeft boven het logboek de kaart *Kosten van de afbeeldingen*. OpenAI telt bij elke afbeelding de **tokens** (tekstinvoer, beeldinvoer en uitvoer); de app
   bewaart ze bij die afbeelding, in dezelfde stap als de afbeelding zelf, samen met de prijzen en de koers van dat moment. Per **set** (wat één keer *Maak afbeeldingen* maakte) zie je het doel, het moment, het aantal
   afbeeldingen, de tokens (invoer en uitvoer apart) en de kosten in euro's (en in dollars), en daarboven het totaal van **deze maand** en van **alles**. De kosten zijn de tokens maal de **prijs per miljoen tokens** (in dollar), omgerekend met
   **jouw koers**; een set wordt op centen afgerond voordat de sets worden opgeteld, zodat de bedragen op het scherm kloppen met het totaal.
   - **Prijzen** (*Prijzen en koers*, onder de lijst). Voor `gpt-image-2` kent de app de lijstprijs van OpenAI (Standard, gelezen op 12 november 2026 op openai.com/api/pricing): tekstinvoer $ 5, beeldinvoer $ 8 en
     uitvoer $ 30 per miljoen tokens; die gelden zolang je niets invult en je kunt ze overschrijven. Controleer ze: OpenAI kan ze wijzigen. Voor een **ander model** is geen prijs bekend: dan krijgt een afbeelding
     geen bedrag (alleen tokens) tot je prijzen invult, en wissel je van model, dan vervallen de prijzen die je voor het vorige invulde. Een nieuwe prijs geldt voor afbeeldingen die je daarna maakt; wat al gemaakt is, blijft tegen de prijs van toen.
   - **Koers** (euro per dollar). Die vul **jij** in, bijvoorbeeld de koers waarmee je creditcard omrekent; de app verzint er geen en haalt er niet een op. Zolang er geen koers is, staan de kosten in dollars en zegt de kaart dat.
     Een afbeelding gebruikt de koers van het moment dat hij gemaakt werd; een afbeelding van vóór je een koers invulde gebruikt de koers van nu.
   - **Wat niet meetelt.** Afbeeldingen van vóór deze functie (daar zijn geen tokens van bekend), en een afbeelding die mislukte (OpenAI rekent die niet als gemaakt; er komt geen regel). Meldt OpenAI bij een gemaakte afbeelding niet
     (volledig) hoeveel tokens het telde, dan staat er *OpenAI meldde geen tokens* en geen bedrag: de app rekent niet met een gok. De regel van een set blijft staan als je de berekening verwijdert (het geld is uitgegeven; nummer en naam blijven bewaard).
   - **Een berekening, geen factuur.** De bedragen zijn de tokens die OpenAI meldt, maal de prijzen en de koers die jij kiest. Je factuur van OpenAI kan afwijken (belasting, tegoed, een andere koers, prijswijzigingen).
   Alleen beheerders zien de kaart.

De foto en de gemaakte afbeeldingen staan in de database (tabel `project_images`) en zitten in de back-up; de API-sleutel zit er bewust niet in. De wachtrij en het logboek
(`ai_image_jobs`, `ai_image_log`) beschrijven lopend werk en geschiedenis en zitten er niet in; **de kosten (`ai_image_usage`), de prijzen en de koers zitten er wel in**. De foto en
je omschrijving gaan naar OpenAI; wat daar mee gebeurt volgt hun voorwaarden.

## Omzet en marge

Het menu *Omzet en marge* (onder *Verkoop*) laat zien wat je bestellingen hebben opgeleverd. Bovenaan staan de kaarten *Deze week*, *Deze maand*, *Dit kwartaal* en *Dit jaar* met de **marge** en daaronder de omzet, de kosten en het aantal bestellingen. Eronder kies je een **week, maand, kwartaal of jaar**, of **Maanden**: dan tik je zelf in hoeveel maanden (2 tot en met 24, bijvoorbeeld 2 of 4) en loopt de periode tot en met de huidige maand. Met de pijltjes loop je naar een vorige of volgende periode (*Nu* springt terug) en je ziet de totalen van die periode, een staafgrafiek (per dag, of per maand bij een kwartaal, een jaar of een aantal maanden; het onderste, grijze deel is de kosten, het bovenste de marge, dus de hoogte is de omzet) en een tabel met de bestellingen en een totaalregel.

- **Omzet** is wat de klant betaalt **zonder btw**. Dit volgt de prijs van de regels op de bestelling, dus met een korting of extra marge, niet de prijs die het model nu heeft. Zijn de kosten hoger dan de omzet (door kortingen), dan is de marge negatief en kleurt het kostendeel van de staaf rood. **Kosten** zijn de kostprijs van de regels (filament, onderdelen, verpakking, printtijd en energie, zoals de berekening ze had toen de regel werd gemaakt) maal het aantal. **Marge** is omzet min kosten; *Marge van de omzet* is dat als percentage.
- Een bestelling telt mee op haar **besteldatum** en alleen zodra ze op *Verstuurd* of *Afgehandeld* staat. Met de schakelaar *Ook bestellingen die nog niet verstuurd zijn* tellen *Nieuw*, *In behandeling* en *Verwerkt* ook mee. Een *Geannuleerde* bestelling telt nooit mee, ook niet met die schakelaar.
- Een regel **zonder kostprijs** (een eigen regel, zoals verzendkosten) telt als omzet zonder kosten. Staat zo'n regel in de periode, dan zegt de pagina dat de marge daar iets te ruim is.
- De server rekent alles uit (`backend/app/reports.py`, `GET /api/reports/sales`); een week loopt van maandag tot en met zondag, een kwartaal is januari–maart, april–juni, juli–september of oktober–december. Met de pijltjes schuif je bij *Maanden* steeds op met het aantal maanden dat je koos (bij 4 maanden: de 4 maanden daarvoor).

## Voorraad van verpakking, onderdelen en accessoires

*Verpakking*, *Onderdelen* en *Accessoires* houden een **voorraad** bij: hoeveel er op de plank liggen (in de eenheid van het item: stuks, meter of gram). Het getal is **vast en kun je niet intypen**. In het formulier van een item staat de actuele voorraad, daaronder *Toevoegen aan voorraad* met een **−** en een **+** (van -10 tot +50) en een knopje *Toepassen*. *Toepassen* werkt alleen wat het formulier laat zien bij; pas als je op *Opslaan* klikt wordt het aantal bij de voorraad opgeteld (de server telt het erbij op, dus een bestelling die tussentijds is opgeslagen gaat niet verloren). Een negatief aantal boekt een foutje af; je kunt niet meer afboeken dan er ligt. Bij een nieuw item is wat je toepast de beginvoorraad.

- **Een bestelling schrijft af.** Zodra je een bestelling opslaat gaan de items ervan van de voorraad: verpakking en accessoires die je op de bestelling kiest (en de accessoires van een model, als de berekening ze per stuk telt), en de **onderdelen** en verpakking die in de berekening van een model staan, per stuk, keer het aantal. Wijzig je de bestelling, dan verschuift alleen het verschil; *Geannuleerd* of de bestelling verwijderen geeft alles terug. Wat een bestelling heeft afgeschreven staat per bestelling vastgelegd (tabel `stock_bookings`), zodat niets dubbel of kwijt gaat. Bestel je meer dan er ligt, dan gaat de voorraad onder nul en kleurt hij rood.
- **Voorraadoverzicht** (menu *Voorraadoverzicht*, bovenaan *Voorraad*): welke soorten filament nog **minder dan 1 kilo** hebben (zonder aantal: het filament komt uit Spoolman, de Bambu-cloud of je rollen) en van alle verpakking, onderdelen en accessoires precies hoeveel er is. De server rekent het uit (`GET /api/stock-overview`).
- De voorraad zit in de back-up (formaatversie 12), samen met wat elke bestelling heeft afgeschreven.

### Printplanning

Het menu *Printplanning* (onder *Verkoop*) is de lijst van alles wat nog geprint moet worden voor de bestellingen met de status **In behandeling**. Elke **plate** van elk model staat op een eigen regel, met de printtijd die de slicer voorspelde (uit het geslicete bestand van de berekening), en een link naar de bestelling. Een regel van 3 stuks print de plate 3 keer: elk stuk staat als **eigen regel** op de lijst (*Stuk 1 van 3*, *Stuk 2 van 3*, …), met de tijd van één plate en een eigen start. Geef een plate een **start** (datum en tijd) en de kolom *Klaar* toont hoe laat hij af is; geplande plates staan bovenaan, op starttijd. Het kruisje naast de start haalt hem weer weg.

- Kan de printtijd niet worden gelezen (het model heeft geen printbestand, het bestand is niet geslicet, de slicer geeft geen tijd, of de bestelling heeft helemaal geen modelregel), dan staat de regel er toch, met een **waarschuwing**. Je kunt er wel een start aan hangen; er is dan geen eindtijd.
- Heeft de plate in de slicer (Bambu Studio, OrcaSlicer) een **naam**, dan staat die vet op de regel; heeft hij er geen, dan staan de namen van de objecten die erop staan er (bijvoorbeeld *Vaas, Deksel*). Dat lees je zo ook in de keuzelijst *Plaat* bij het printbestand van een model. Namen en afbeelding worden bij het uploaden uit het bestand gelezen; een bestand dat eerder is opgeslagen krijgt ze de eerste keer dat het wordt getoond.
- Heeft de slicer een **afbeelding** van de plate in het bestand gezet, dan staat die klein links op de regel (en bij het printbestand van het model). Met de muis erboven zie je hem groot in een pop-up, om te zien wat er echt op de plate ligt; aantikken (of klikken) opent hem in de afbeeldingenviewer.
- Eigen regels (zoals verzendkosten), verpakking en optionele regels worden niet geprint en staan er dus niet.
- Alleen de gekozen start wordt bewaard (tabel `print_plan`, ook in de back-up, formaatversie 14); de plates en tijden worden telkens uit de bestanden gelezen (`backend/app/printplan.py`, `GET`/`PUT /api/print-plan`).

## Bestellingen en facturen

**Klanten** (menu *Klanten*): een klant heeft een klantnummer, naam, adres, postcode, plaats, land, e-mail, telefoon en een notitie (alleen voor jezelf). Ook geef je aan waar de klant **vandaan komt** (*Herkomst*: *Marktplaats*, *Webshop*, *Overig*, of niets ingevuld). Kies je *Marktplaats*, dan kun je er het webadres van het **profiel** van de klant op Marktplaats en van het **gesprek (de chat)** met die klant bij zetten; een adres dat is ingevuld staat als een **knop** (met het pictogram van Marktplaats) die in een nieuw tabblad opent, met achter de knop het **potlood** om het te bewerken en de **prullenbak** om het te wissen; een leeg adres toont zijn veld (het vinkje zet het om in een knop). In het klantenoverzicht staan ze, op de tegel en in de lijst, als knopjes *Profiel* en *Chat*. Een adres moet met `http://` of `https://` beginnen. Kies je later een andere herkomst, dan worden de twee adressen bij het opslaan gewist: ze horen alleen bij *Marktplaats*. De herkomst staat ook in het klantenoverzicht (een kolom, en een filter bij *Filteren*) en kan worden gekozen in het venster *Nieuwe klant aanmaken* van een bestelling. Net als de notitie komt de herkomst niet op een factuur of label, niet in de bestelling (die kopieert alleen wat op de factuur staat) en niet in `/api/v1` of de webhooks; wel in de back-up. Laat je het klantnummer leeg, dan krijgt de klant het volgende vrije hele getal (`1`, `2`, …); een eigen nummer (`K9999`) mag ook, maar is uniek (hoofdletters tellen niet). Een klant met bestellingen kan niet verwijderd worden. Bestaande bestellingen kregen bij het bijwerken automatisch een klant: één per naam + klantnummer, met een vrij nummer als het klantnummer leeg of dubbel was.

**Bestellingen** (menu *Bestellingen*): *Nieuwe bestelling* vraagt de besteldatum en leverdatum, de **klant** (kies een bestaande klant of maak er op dat moment een aan; een bestelling hoort altijd bij een klant; de gegevens staan bij de klant) en de modellen. De bestelling bewaart een kopie van de klantgegevens: bewerk je een klant, dan verandert die kopie in zijn bestellingen **zonder factuur**; een factuur die al een nummer heeft blijft zoals hij was, tot je de bestelling opnieuw opslaat. Bij *Model toevoegen* zoek je een berekening op nummer (`2`, `#2`)
of op een deel van de naam; kies je hem nog eens, dan gaat het aantal omhoog. Staan de productafbeeldingen aan (`AI_IMAGES_ENABLED`), dan zie je bij elk model in die lijst, en bij de regel van het model op de bestelling, de **omslagfoto** van de berekening als miniatuur. Tik of klik je op de miniatuur bij de regel, dan opent de foto groot in een **pop-up** (sluiten met het kruisje, Escape, een klik ernaast of de terug-beweging op Android). Een model op een bestelling begint met de **verkoopprijs van het model** zoals die er op dat moment uit zag, met de afronding die het model heeft; die prijs staat als *Verkoopprijs van het model* onder de regel. Heeft het model een eigen **verpakking** in de berekening, dan staat hier de **kale verkoopprijs, zonder die verpakking** (de kostprijs van de regel is ook zonder verpakking); de bestelling zegt dat onder de regels, en je kiest de verpakking van deze bestelling zelf met *Verpakking toevoegen*. Wil je er iets bij, dan tik je een **extra marge (%)** in: die komt bovenop die prijs en wordt afgerond zoals het model afrondt (de prijs wordt nooit lager). De marge mag ook **negatief** zijn, tot -100%: dat is een **korting**, bijvoorbeeld voor een klant die nog de oude prijs krijgt terwijl je het model duurder hebt gemaakt (-10 = 10% korting; -100 = gratis). De kostprijs blijft staan, dus *Omzet en marge* laat zien wat er echt overblijft. De regel bewaart ook de **kostprijs** (excl. btw), voor het omzetoverzicht. De prijs per stuk wordt door de server uitgerekend; een latere wijziging van de berekening verandert een bestelling niet, tenzij je op de **sync-knop** naast het model klikt: die haalt de verkoopprijs en kostprijs van de berekening zoals die nu is opnieuw op (extra marge, btw en aantal van de regel blijven; sla de bestelling daarna op). Een bestelling heeft zelf geen afronding meer; één die vóór deze functie is gemaakt houdt de zijne voor de regels die er al waren, en die regels houden precies de prijs die erbij stond, dus ook een factuur die al is gemaakt verandert niet. Eigen regels houden de prijs die je typt. Met *Eigen regel toevoegen* komt er een regel bij die niet bij een berekening hoort
(bijvoorbeeld verzending). De **totalen rekent de server uit** (`backend/app/orders.py`, nooit de browser): de btw wordt per tarief
uit de som van de regels gehaald, zodat wat de klant betaalt precies de som van de regels is. In het overzicht (tegels of lijst, zie *Overzichten*) filter je op status
en zoek je op *Betreft*, naam, klantnummer, plaats, bestelnummer of factuurnummer. Elke bestelling heet daar naar haar **Betreft** (staat er niets, dan “Bestelling” met het nummer, zoals op de factuur), met de klantnaam kleiner eronder; sorteren op *Betreft* of *Klant* kan in de keuzelijst; de status zet je daar met één keuzelijst, of in de bestelling zelf. *Opslaan*, *Dupliceren* en *Verwijderen* staan in de titelbalk van de bestelling, net als bij een 3D-model en een klant.

**Een bestelling dupliceren**: *Dupliceren* in de titelbalk maakt een nieuwe bestelling voor dezelfde klant met **alles wat de bestelling zelf bevat**: de *Betreft*, de notitie, de afronding en elke regel met zijn prijs, kostprijs, marge, btw, aantal, berekening en of hij optioneel is (verpakking en accessoires zijn gewone regels, dus ze gaan mee). Wat bij het moment hoort niet: de kopie heeft status *Nieuw*, de besteldatum van vandaag, geen leverdatum en **geen factuur**: het factuurnummer en de datum worden maar één keer uitgegeven en de factuur-pdf is die van de ander. Ook het label van de vervoerder blijft bij het origineel: het noemt dat ene pakket. De klantgegevens zijn die de klant nu heeft (niet de kopie die een factuur bewaarde). De kopie krijgt een eigen bestelnummer, en een ontvanger van webhooks krijgt `order.created`. Heb je in de bestelling iets getypt dat nog niet is opgeslagen, dan vraagt de app eerst op te slaan: de kopie wordt van de opgeslagen bestelling gemaakt.

**Een klant dupliceren**: *Dupliceren* in de titelbalk van een klant maakt een nieuwe klant met dezelfde naam (met *(kopie)* erachter, zodat je hem niet voor het origineel aanziet), adres, contactgegevens, notitie en herkomst (met de Marktplaats-links), en het volgende vrije klantnummer. De bestellingen blijven bij de klant voor wie ze gemaakt zijn. De kopie opent meteen, om te veranderen wat anders is.

**Wacht op betaling**: kies deze status in het overzicht of de bestelling zolang de betaling nog moet binnenkomen. Dit is een open bestelling: het filament blijft gereserveerd en de bestelling telt in het omzetoverzicht alleen mee als *Open bestellingen meenemen* aanstaat. De status verandert niet automatisch wanneer er betaald wordt; je kiest zelf de volgende status.

**Filament reserveren.** Zolang een bestelling op *Nieuw*, *Wacht op betaling*, *In behandeling* of *Verwerkt* staat, houdt hij het filament vast dat zijn modellen nodig hebben (de filamentregels van de berekening, in gram per stuk, maal het aantal; accessoires en verpakking tellen niet mee). Er wordt **niets afgeboekt**: de rol houdt zijn gewicht, want de voorraad wordt bijgewerkt door Spoolman (of door *Filament afboeken* bij de berekening). In de bestelling toont het blok *Filament* per kleur wat nodig is, wat beschikbaar is (voorraad min wat andere open bestellingen al vasthouden) en een waarschuwing met het tekort in gram als het niet genoeg is. **In de lijst met bestellingen** staat bij een open bestelling die te weinig filament heeft een oranje label *Te weinig filament*, met erachter welk filament het is en hoeveel er tekortkomt; zo zie je het zonder de bestelling te openen. Vragen twee open bestellingen samen meer van een kleur dan er is, dan krijgen beide het label (het tekort is wat er in totaal ontbreekt), en het label verdwijnt zodra de status op *Verstuurd*, *Afgehandeld* of *Geannuleerd* komt. Op de pagina *Filament* staat bij elke soort wat er gereserveerd en beschikbaar is. Zodra de status op *Verstuurd*, *Afgehandeld* of *Geannuleerd* komt (of de bestelling wordt verwijderd) is de reservering weg: er wordt niets bijgehouden dat je kunt vergeten, het wordt elke keer uit de open bestellingen uitgerekend. Zet de status dus pas op *Verstuurd* als de print klaar is: tussen het afdrukken (Spoolman boekt het gebruik) en die status telt het filament dubbel. Bij *Geannuleerd* wordt er niets geprint, dus het filament is meteen weer vrij; zet je de bestelling terug op een open status, dan wordt het opnieuw vastgehouden.

**Bestellingen aan een andere klant toewijzen**: kies in het overzicht met *Selecteren* een of meer bestellingen (bij *Bestellingen* kun je eerst op klant filteren om ze allemaal te vinden) en kies *Toewijzen aan klant*. Je kiest de klant, ziet wat er gaat gebeuren en bevestigt; de server doet **alles of niets**. De bestellingen nemen de gegevens van die klant over, zoals bij opslaan, en elke gewijzigde bestelling meldt `order.updated` aan de webhooks. Een bestelling **met een factuur** kan niet gekozen worden en wordt door de server geweigerd (409): die factuur is voor de klant gemaakt van wie hij was, en wat een factuur zegt wordt nooit herschreven. Maak daar zo nodig een nieuwe bestelling van (*Dupliceren*). Bestellingen die al bij die klant horen blijven zoals ze zijn.

**Losse accessoires op een bestelling**: met *Accessoire toevoegen* kies je een accessoire uit je lijst (*Onderdelen → Accessoires*, gearchiveerde staan er niet bij) en komt het als optionele regel tegen inkoopprijs (marge 0, aanpasbaar) op de bestelling, ook zonder berekening. Kies je hetzelfde nog eens, dan gaat het aantal omhoog. Een accessoire per meter of per kg krijgt dat achter de omschrijving.

**Verpakking op een bestelling**: met *Verpakking toevoegen* kies je verpakkingsmateriaal uit je lijst (*Verpakking*, gearchiveerde staan er niet bij) en komt het als regel (niet optioneel) tegen inkoopprijs (marge 0, aanpasbaar) op de bestelling. **Verpakking staat nooit als aparte regel op de factuur**: de regel telt mee in het totaal van de bestelling (en dus in het totaalbedrag, de btw en het te betalen bedrag), maar wordt niet getoond, ook niet in een Word-sjabloon of in wat een andere applicatie via de API ziet. In plaats daarvan zit de prijs van de verpakking **in de prijs van het product**: de factuur laat het product tegen de verkoopprijs zien *inclusief* verpakking, en de regels tellen samen op tot het totaal. Zijn er meer producten, dan wordt de verpakking verdeeld over de regels met hetzelfde btw-tarief, naar verhouding van hun prijs (optionele regels, zoals een accessoire, pas als er niets anders is); de prijs per stuk is dan het regeltotaal gedeeld door het aantal, op de cent. Heeft geen enkele getoonde regel het btw-tarief van de verpakking, dan zit die alleen in het totaal. In de bestelling staat onder zo'n regel dat hij niet op de factuur komt. Een bestelling met alleen verpakking kun je niet factureren. Verpakking die al vóór deze regel op een bestelling stond, blijft zoals ze was (gewoon gefactureerd): de app raadt dat niet op de naam, en een gemaakte factuur wordt nooit herschreven; wil je die niet meer op de factuur, verwijder de regel en voeg de verpakking opnieuw toe met *Verpakking toevoegen*. Kies je hetzelfde nog eens, dan gaat het aantal omhoog. Wat je per bestelling nodig hebt (één doos voor drie modellen) bepaal je dus zelf, in plaats van per model.

**Accessoires op een bestelling**: kies je een berekening die accessoires (kabels, laders) heeft, dan komt het model op één regel en elke accessoire op een eigen regel, aangevinkt als *Optioneel (accessoire)* en tegen **inkoopprijs** (marge 0, met btw). Die inkoopprijs gaat van de prijs van het model af, zodat de modelregel en zijn accessoires samen precies de verkoopprijs van het model zijn. Zo'n regel kun je aanpassen of weghalen als de klant hem niet wil, en je kunt elke regel zelf als optioneel markeren. Optionele regels tellen gewoon mee in het totaal, maar de factuur zet ze **apart onder het kopje *Accessoires (optioneel)*** na de andere regels, want het product werkt ook zonder. In een Word-sjabloon, waar één rij voor elke regel wordt herhaald, staat achter de omschrijving *(optioneel)*.

**Facturen**: *Factuur genereren (PDF)* maakt de factuur van de bestelling als **PDF**, bewaart hem op de server en downloadt hem. De eerste keer krijgt de factuur een
nummer (`JJJJ-0001`, per jaar doorgeteld, nooit tweemaal uitgegeven) en een factuurdatum (vandaag, daarna aan te passen);
daarna maakt dezelfde knop (*Factuur opnieuw genereren*) hem opnieuw met hetzelfde nummer en wat de bestelling nu zegt, en vervangt de bewaarde PDF. *Factuur downloaden (PDF)* geeft de bewaarde PDF zoals hij gemaakt is, zonder opnieuw te genereren. De PDF’s staan in de database (en in de back-up van de app). Gegevens van je bedrijf (naam, adres, telefoon, e-mail, website, KvK, btw-nummer, IBAN en BIC, betaaltermijn, taal
van de factuur, een tekst onderaan en of er een betaal-QR op komt) vul je in onder *Instellingen → Zakelijk → Bedrijfsgegevens*, je
**logo** (PNG of JPEG, maximaal 2 MB) onder *Instellingen → Zakelijk → Logo*. Per bestelling vul je ook het **klantnummer** en een
**Betreft**-regel in (leeg: “Bestelling” met het nummer).

**De ingebouwde factuur** heeft de layout van het voorbeeld dat de eigenaar aanleverde (Open Sans, A4): het logo linksboven, rechts de
bedrijfsgegevens (naam en adres, daaronder in kleine letters btw-nummer, KVK, telefoon, e-mail, website, IBAN en BIC), links het
adres van de klant, rechts factuurdatum, vervaldatum en klantnummer, dan *Factuur: nummer* en *Betreft:*, een tabel met aantal,
beschrijving en het bedrag excl. en incl. btw per regel (met het btw-tarief eronder), de totalen per btw-tarief (*Btw hoog (21%)*,
*Btw laag (9%)*), de betaalzin en een **betaal-QR**. Datums staan als `dd/mm/jjjj`. De QR is een SEPA-code (EPC069-12) die bankapps
lezen: bedrag, IBAN, naam en factuurnummer worden ingevuld (dus geen iDEAL-link); hij komt er alleen als IBAN en bedrijfsnaam zijn
ingevuld en je hem niet hebt uitgezet. Onder *Instellingen → Zakelijk → Betaal-QR* zet je de QR-code **uit** (dan staat er niets op de factuur en verdwijnt `{{betaal_qr}}` uit een Word-sjabloon) of vul je een **eigen betaallink** in: een https-adres met de velden `{bedrag}` (29.20), `{bedrag_cent}` (2920), `{factuurnummer}`, `{klantnummer}`, `{betreft}`, `{iban}` en `{bestelnummer}` (elk veilig voor een adres gemaakt), bijvoorbeeld `https://betaal.voorbeeld.nl/factuur/{factuurnummer}?bedrag={bedrag}`. Die link komt dan in de QR-code, ook zonder IBAN; leeg laten geeft de SEPA-code. Per regel zijn netto en btw zo verdeeld dat de regels precies optellen tot de totalen
(`orders._split_net`: afgerond naar beneden, de overgebleven centen naar de grootste resten). Het lettertype (Open Sans, SIL Open Font
License) staat in `backend/app/fonts/` met zijn licentie; ontbreekt het, dan valt de PDF terug op Helvetica.

**Sjabloon** (*Instellingen → Zakelijk → Factuursjabloon*, maximaal 5 MB, één tegelijk; een nieuw bestand vervangt het vorige):

- **Zonder sjabloon** gebruikt de app de ingebouwde PDF hierboven.
- **Word (`.docx`)**: zet velden tussen dubbele accolades in je document (kop, voet en tabellen werken ook). Eén tabelrij met
  `{{regel.omschrijving}}`, `{{regel.aantal}}`, `{{regel.bedrag_excl}}`, `{{regel.bedrag_incl}}`, `{{regel.btw}}` (ook `{{regel.prijs}}`
  per stuk, `{{regel.totaal}}`, `{{regel.nr}}` en `{{regel.optioneel}}`, dat *optioneel* zegt bij een accessoire en anders leeg is) wordt voor elke regel van de bestelling herhaald; een sjabloon zonder zo'n rij wordt bij het uploaden geweigerd. De factuur is altijd een PDF: de app zet
  het Word-bestand met LibreOffice (zit in de Docker-image) om, met de lettertypen die op de server staan (Open Sans zit erbij; een ander lettertype in je sjabloon wordt vervangen als het ontbreekt, controleer dat in de PDF). Een veld dat niet bestaat blijft zichtbaar in de factuur staan, zodat je een typefout ziet.
  `{{logo}}` en `{{betaal_qr}}` worden afbeeldingen (je logo en de betaal-QR; zonder logo of IBAN verdwijnt de tekst). *Voorbeeldsjabloon
  downloaden* geeft een Word-bestand in dezelfde layout als de ingebouwde factuur, om mee te beginnen; het gebruikt Open Sans (Word
  neemt een ander lettertype waar het ontbreekt).
- **PDF als briefpapier**: de eerste pagina van je PDF blijft zoals hij is (logo, bedrijfsgegevens) en de factuur wordt erop gezet,
  tussen de marges boven en onder die je bij het uploaden opgeeft (standaard 55 en 25 mm; later aan te passen met *Marges
  opslaan*). Het logo en de bedrijfsgegevens uit de instellingen worden dan niet nog eens afgedrukt (de betaal-QR wel). Een lange bestelling loopt door op een
  tweede pagina op hetzelfde briefpapier.

**Factuurnummer-sjabloon:** onder *Instellingen → Zakelijk → Bedrijfsgegevens* stel je in hoe factuurnummers eruitzien: een voorvoegsel naar keuze en daarachter het volgnummer, standaard `{JJJJ}-{NNNN}` (2026-0001). `FLX-{JJJJ}-{NNNN}` geeft FLX-2026-0001; `{JJJJ}`/`{YYYY}` is het jaar en `{JJ}`/`{YY}` het jaar in twee cijfers (de teller begint dan elk jaar opnieuw bij 1); het aantal N's is het minimum aantal cijfers; zonder jaar telt het gewoon door. Precies één volgnummer, daaromheen alleen letters, cijfers, spatie en `. _ / -` (max. 40 tekens). Een wijziging geldt voor nieuwe facturen; een factuur die al een nummer heeft houdt dat. Een nummer dat al bestaat wordt overgeslagen.

Beschikbare velden (ook te zien onder *Beschikbare velden* bij het sjabloon): `logo`, `betaal_qr`, `factuurnummer`, `factuurdatum`,
`vervaldatum`, `betreft`, `bestelnummer`, `besteldatum`, `leverdatum`, `opmerking` (de notities van de bestelling), `klant.naam`,
`klant.nummer`, `klant.adres`,
`klant.postcode`, `klant.plaats`, `klant.postcode_plaats`, `klant.land`, `klant.email`, `klant.telefoon`, `klant.adresblok` (naam, adres,
postcode en plaats, land onder elkaar), `bedrijf.naam`, `bedrijf.adres`, `bedrijf.postcode`, `bedrijf.plaats`, `bedrijf.land`,
`bedrijf.email`, `bedrijf.telefoon`, `bedrijf.website`, `bedrijf.kvk`, `bedrijf.btw_nummer`, `bedrijf.iban`, `bedrijf.bic`,
`bedrijf.tekst`, `totaal_excl`, `btw_totaal`, `totaal`, `btw_overzicht` (per tarief, labels en bedragen samen), `btw_labels` en
`btw_bedragen` (dezelfde regels apart, om in twee kolommen te zetten), `betaaltekst` (bedrag, vervaldatum en factuurnummer) en de
regelvelden hierboven. Het sjabloonbestand, het logo en de gemaakte factuur-PDF’s staan in de **database** (niet onder `UPLOAD_DIR`), dus ze blijven bestaan als je de container opnieuw bouwt of de uploads-map kwijtraakt; ze worden met de rest meegenomen in de
back-up van de app. Een sjabloon of logo van een eerdere versie (nog als bestand onder `UPLOAD_DIR`) wordt de eerste keer dat het gebruikt wordt in de database gezet; is dat bestand al weg, upload het dan één keer opnieuw. Word- en PDF-bestanden worden als onbetrouwbaar behandeld: grootte en uitgepakte grootte zijn begrensd, Word
wordt gelezen met `python-docx` (zonder XML-entiteiten) en PDF alleen met `pypdf`; er wordt niets uitgevoerd.

**Een label maken**: naast de factuur maak je bij een bestelling een **label** als PDF, om op een pakket te plakken. Wat daarvoor mogelijk is, stel je één keer in onder *Instellingen → Labels* (groep *Gegevens*, alleen beheerders). Een **sjabloon** heeft een naam, een **vel** (het papier waarop je print en waar de labels op staan), een **opmaak** (hoe één label eruitziet) en de **velden** die op het label komen: het afzendadres (je bedrijfsgegevens), het logo, het land en het telefoonnummer van de ontvanger, het bestelnummer, het klantnummer en de *Betreft*. Het adres van de ontvanger staat er altijd op; zet je alle velden uit, dan is dat het enige wat er staat, midden op het label, zonder lege plekken voor wat er niet is. Een sjabloon uit de tijd vóór de velden drukt alles af, zoals het deed. Er zijn **vellen voor A4 en voor Letter (8,5 × 11 inch)**, elk met 1, 2, 4, 6 of 8 labels (bij A4 met 2: twee A5-labels boven elkaar; met 4: A6; met 8: A7), en twee **opmaken**. *Verzendlabel*: het adres van de klant groot in het midden, bovenaan jouw adres (en je logo als je er een hebt) en onderaan het bestelnummer, het klantnummer en de *Betreft*; op een label kleiner dan A5 wordt alles in verhouding kleiner gezet, maar nooit kleiner dan 5,5 punt. *Compact*, voor kleine labels: één regel afzender bovenaan, het adres groot eronder en onderaan één regel met bestelnummer, klantnummer en *Betreft*; het logo blijft er weg. De vellen hebben geen marge en geen ruimte tussen de labels (de labels verdelen het hele vel gelijk); de opmaak houdt zelf een rand vrij binnen het label. Voor stickerpapier met een vaste marge of tussenruimte is een eigen vel één regel in `backend/app/labels.py`. De plekken heten *Label 3 (rij 2, kolom 1)*: geteld van linksboven, rij voor rij. Een te lang adres wordt eerst afgebroken, dan kleiner gezet en pas als het echt niet past afgekapt, zodat het nooit buiten het label komt. In de bestelling (rechts, onder *Factuur*) kies je het sjabloon en de **plek op het vel** (boven of onder) en klik je op *Label maken*: je krijgt een PDF van één A4-vel met **één** label op die plek, zodat een half gebruikt vel stickerpapier weer door de printer kan. Na het maken springt de plek naar het volgende label op het vel; het sjabloon en de plek onthoudt de browser. Het label zegt wat de bestelling nu zegt en volgt de taal van de factuur (*Instellingen → Zakelijk → Bedrijfsgegevens*). Een label wordt **niet bewaard**: het wordt elke keer opnieuw gemaakt, krijgt geen nummer en verandert niets aan de bestelling. De sjablonen staan bij de gedeelde bedrijfsinstellingen (zie *Gedeeld of persoonlijk*), dus ze zitten in de back-up, en iedereen kan een label maken. Een ander vel, een andere opmaak of een extra veld toevoegen is één regel in `backend/app/labels.py` (`FORMATS`, `LAYOUTS`, `FIELDS`) plus de teksten in `backend/app/lang`; de keuzelijsten in de app volgen vanzelf.

**Labels van meerdere bestellingen in één keer**: op de pagina *Bestellingen* staat rechtsboven *Labels printen*. Je kiest het **sjabloon** en de **plek van het eerste label** op het eerste vel. Die begint altijd op plek 1, ook als je daarvoor een los label maakte; is het vel half gebruikt, kies dan de eerste vrije plek. Bij *Bestellingen met de status* bepaal je welke bestellingen in de lijst staan: standaard de open bestellingen, dus die nog niet verstuurd zijn (*Nieuw*, *Wacht op betaling*, *In behandeling* en *Verwerkt*). In de lijst heeft **elke bestelling een eigen vinkje**; haal je het weg, dan krijgt die bestelling geen label. *Alles selecteren* en *Selectie wissen* werken op de bestellingen in de lijst. Heeft een bestelling een **PostNL-label** (zie hieronder), dan staat er een tweede vinkje *PostNL-label* bij: dat label komt dan ook mee, op een plek van het vel zoals het ook in de bestelling zelf wordt geplaatst. Zo'n bestelling begint met alleen het PostNL-label aangevinkt, want dat is het label dat op het pakket hoort; vink ook het eigen label aan als je beide wilt, dan neemt elk een plek. Onder de lijst staat hoeveel labels het worden en op hoeveel pagina's. *Labels maken* geeft **één PDF**, op volgorde van bestelnummer, met de labels op de plekken van het vel na elkaar; is het vel vol, dan begint in dezelfde PDF een nieuw vel. Een eigen label is precies het label dat je ook in de bestelling zelf maakt, met het sjabloon, de velden en de taal van de factuur, en het zegt wat de bestellingen nu zeggen. Na het maken springt de plek door naar de volgende vrije plek op het laatste vel, ook voor het label dat je daarna in een bestelling maakt. In één PDF passen hoogstens 200 labels.

**Het label van de vervoerder**: krijg je van Marktplaats een PDF-label van PostNL, dan hoort dat bij de **bestelling** en niet bij de klant. Onder *Label* in de bestelling staat de zone *Sleep het label van PostNL hierheen*: sleep het PDF-bestand uit je mail erop, of kopieer het bestand en plak het met Ctrl+V (⌘V) (dat kan overal op de pagina, tenzij een venster open staat), of klik op de zone om het te kiezen. Een nieuw label vervangt het oude; met het prullenbakje haal je het weg. *Vervoerderslabel maken* geeft een PDF van één A4-vel met dat label op de plek die je bij *Plek op het vel* koos: hetzelfde sjabloon, hetzelfde vel en dezelfde plek die doorspringt als bij het eigen label, want het is één vel stickerpapier. Het label wordt niet opnieuw getekend maar zo groot als past in de plek (met een rand van 4 mm) en nooit uitgerekt neergezet: een A6-label van PostNL wordt zo ongeveer 1,34 keer zo groot op een A5-label, en de streepjescode blijft scherp. Komt het label als **A4-pagina** met het label van 10 × 15 cm (in een kader) alleen bovenaan, zoals het PostNL-label dat je via Marktplaats print, dan wordt de pagina op dat kader **bijgesneden** voordat hij wordt bewaard: anders zou de hele A4-pagina in de plek moeten passen en kwam het label op nog geen helft van de grootte uit. Een label dat zelf een hele pagina is (de A6-variant) blijft zoals het is. Van het sjabloon telt alleen het **vel**; de opmaak en de velden doen niet mee. Het bestand moet **één pagina** zijn (een PDF met meer pagina's wordt geweigerd, zodat er nooit stilletjes een label ontbreekt), mag geen wachtwoord hebben en is hoogstens 2 MB. Bewaard wordt niet het bestand zoals het kwam maar een nieuwe PDF van die ene pagina: koppelingen, scripts, bladwijzers en metadata gaan er niet in mee, en een gedraaide pagina wordt rechtgezet. Geeft je webmail een bijlage bij het slepen niet als bestand mee, dan zegt de app dat; sla de bijlage dan eerst op. Het label staat in de **database** en zit in de back-up (formaatversie 11: een oudere versie van de app weigert zo'n bestand, in plaats van de labels stil kwijt te raken). Het gaat weg met de bestelling, een gedupliceerde bestelling krijgt het niet, en er gaat geen webhook voor uit.

## Filamentbibliotheek

*Instellingen → Filamenten* bevat de **bibliotheek**: de gegevens van filamenten (merk, type, materiaal, kleur en kleurcode, **filament-ID**
van de leverancier, artikelnummer (SKU), barcode, bijvulling of met spoel, gewicht, diameter, temperaturen en een richtprijs excl. btw), los van de
rollen in je voorraad. Voeg je onder *Filament* een **nieuwe rol** toe, dan kies je bovenaan het formulier een filament uit de bibliotheek: merk, type,
kleur, gewicht, diameter, temperaturen, barcode en prijs worden ingevuld, de rol begint vol en je kunt alles nog aanpassen. Zonder bibliotheek
(of met *Niet uit de bibliotheek*) werkt het formulier als altijd.

**Kleuren samenvoegen.** Staat één kleur onder twee namen in de bibliotheek (*Geel* en *Yellow*), dan voeg je ze zelf samen: zet in *Instellingen → Filamenten* de knop **Kleuren samenvoegen** aan (alleen voor beheerders), vink de filamenten aan die dezelfde kleur zijn en kies **Samenvoegen…**. Je kunt alleen filamenten van hetzelfde merk, hetzelfde materiaal en dezelfde lijn
samen kiezen (*Basic* telt als geen lijn); wat anders is, is geen dezelfde kleur. De app stelt de **Engelse** naam voor, je kunt ook een eigen naam typen. **Je ziet eerst de lijst** van wat er verandert, en pas na je bevestiging gebeurt precies dat. Dit werkt **ook zonder Spoolman**.
Wat er verandert: de gekozen entries krijgen de naam, en twee entries die daarna hetzelfde zijn worden **één** (de oudste blijft en neemt over wat de ander meer had; ook een entry die je niet aanvinkte maar die zo een kopie wordt). De **rollen in je voorraad** van die filamenten (zelfde merk en materiaal en dezelfde woorden voor type en kleur,
of dezelfde barcode, of hetzelfde Bambu Lab-ID) krijgen dezelfde naam en zijn in de voorraad daardoor **één soort**. Wordt **Spoolman** gebruikt, dan krijgen ook de filamenten daar die deze filamenten zijn de naam (met de lijn ervoor, behalve bij *Basic*, zoals SpoolmanDB het doet) en worden ze, waar het hetzelfde product is,
**samengevoegd: de spoelen verhuizen en het lege filament in Spoolman wordt verwijderd, wat niet terug te draaien is**; alle regels daarvoor staan bij *Gelijke filamenten samenvoegen* verderop. Een rol die uit Spoolman komt, volgt met de volgende synchronisatie. Is Spoolman niet in gebruik, dan is een rol met een spoelnummer een gewone rol en wordt hij hier hernoemd.
Dit is de enige handeling in de bibliotheek die rollen aanpast, en alleen voor de filamenten die je zelf kiest. Het zoeken van gelijke filamenten zonder zelf te kiezen blijft bestaan als *Gelijke filamenten samenvoegen* bij Spoolman (*Instellingen → Koppelingen*).

Vijf manieren om de bibliotheek te vullen of te delen zonder te typen:

- **Bambu Lab-factuur importeren.** Kies de PDF-factuur uit de Bambu Lab-webshop. De app leest hem (alleen met `pypdf`, met een grens aan grootte en aantal
  pagina’s) en laat eerst zien wat erin staat: per filamentregel het merk, materiaal en type (*PLA* + *Basic*), de kleur, het filament-ID (het nummer tussen
  haakjes achter de kleur), de SKU, het gewicht en de diameter (uit de SKU), of het een bijvulling is (SKU eindigt op `FREE`), de **richtprijs** (de lijstprijs; op de
  factuur staat hij incl. btw, de app rekent om naar excl. btw; een korting is een actie en geen prijs) en de barcode. Per regel kies je of het filament in de bibliotheek komt. **De kleuren worden naar het Engels vertaald** (woord voor woord, in dezelfde volgorde: *Bamboegroen* wordt *Bamboo Green*, *Lila paars* wordt *Lilac Purple*; wat al Engels is
  of wat de app niet kent blijft zoals het is), zoals SpoolmanDB ze noemt, en een filament dat al in de bibliotheek staat, onder een Nederlandse of een Engelse naam, wordt herkend: het krijgt de nieuwe richtprijs en wat het mist en houdt zijn
  eigen naam, er komt geen tweede bij (een bijvulling en een rol met spoel blijven twee filamenten). De bibliotheek zelf is een losstaande lijst van de filamenten die bestaan, geen lijst van wat je hebt. Een filament dat er al staat krijgt de nieuwe richtprijs en
  wat het nog mist (SKU, filament-ID, barcode), maar zijn eigen gegevens worden nooit overschreven.

  **De voorraad vul je per regel aan.** Elke regel heeft naast *Aan bibliotheek toevoegen* een schakelaar **Aan voorraad toevoegen** met een aantal, vooraf ingevuld met het aantal van de factuur (aan te passen, bijvoorbeeld bij een deellevering; 0 of uit = niets).
  De nieuwe rollen zijn vol, krijgen de prijs die je **betaalde** (het bedrag van de regel na korting, gedeeld door het aantal, zonder btw; de bibliotheek houdt de lijstprijs als richtprijs), de barcode van de webshop en wat de bibliotheek van het filament weet (temperaturen, kleurcode),
  en als notitie *Bambu Lab-factuur <nummer>*. Het zijn gewone rollen: een bijvulling en een rol met spoel van één kleur zijn in de voorraad **één soort** (zie *Voorraad per soort*). De schakelaar voor de bibliotheek en die voor de voorraad staan los van elkaar. Alles gaat in één keer, of niets
  (hooguit 200 rollen per factuur). Een oudere schermversie die geen aantal meegeeft, voegt niets aan de voorraad toe.

  **Dezelfde factuur nog een keer.** De app herkent een factuur aan zijn nummer (zonder nummer: het bestelnummer). Is hij al eerder ingelezen, dan zegt de dialoog wanneer en hoeveel rollen toen in de voorraad kwamen, en staat *Aan voorraad toevoegen* uit, zodat een tweede keer niet dubbel telt. Je kunt het bewust toch aanzetten; het blokkeert niets.

  **Ingelezen facturen** (kaart onder *Importeren en delen*, *Instellingen → Filamenten*). Elke import wordt bewaard: factuur- en bestelnummer, de datum van de factuur en van het inlezen, het totaal van de factuur naast het totaal van de regels, en per regel het filament (type, kleur, bijvulling of met spoel, SKU, ID, barcode), het aantal **op de factuur**, het aantal dat **in de voorraad** kwam (een afwijking staat vet), de betaalde prijs per rol en wat er met de bibliotheek gebeurde (nieuw, aangevuld, stond er al, niet toegevoegd). Zo valideer je een import tegen de factuur. Het overzicht zit in de back-up (formaat 9; een oudere back-up laat het leeg bij herstellen) en wordt bij een fabrieksreset gewist. Regels die geen filament zijn worden overgeslagen en genoemd; kloppen de regels niet met het factuurtotaal, dan staat er een waarschuwing. Andere webshops dan Bambu Lab worden niet herkend. **Een regel die op een paginaovergang valt** (de naam en de getallen op de ene pagina, de kleur onder de herhaalde tabelkop van de volgende) wordt toch als één regel gelezen. Kon van een regel de kleur niet worden gelezen, dan waarschuwt de dialoog daar bij naam voor, zodat zo'n regel niet ongezien in de bibliotheek of de voorraad komt.

  **Barcode uit de webshop.** Bij het inlezen zoekt de server elk filament op in de Bambu Lab-webshop en neemt het **ID uit de productaddress** over als *barcode*
  (`…/nl/products/pla-matte?id=43992833229019`: `43992833229019`). Dat is het nummer van één kleur, als bijvulling of met spoel, in één gewicht. De pagina’s van de webshop vermelden
  hun varianten als JSON-LD; een regel van de factuur wordt gevonden op zijn filament-ID tussen haakjes, bijvulling of spoel, en gewicht. Het zijn de ID’s van de **EU-webshop**
  (`eu.store.bambulab.com`): stuurt de webshop de server door naar de winkel van een andere regio (waar de ID’s anders zijn) of is hij niet bereikbaar, dan wordt er niets opgeslagen en staat er een
  waarschuwing; de import werkt dan gewoon door zonder barcodes. Er wordt alleen die ene host benaderd, nooit een adres uit een verzoek. Een barcode verdeelt de voorraad niet: een bijvulling en een rol met spoel van één kleur hebben elk
  een barcode, maar zijn in de voorraad één soort (zelfde merk, type, materiaal, kleur en diameter), net als een rol zonder barcode van die kleur.
- **Rollen toevoegen aan bibliotheek.** De knop zet de filamenten van alle rollen in je filamentlijst (gearchiveerde rollen niet) in de bibliotheek, zodat je ze met anderen kunt delen
  (exporteren of de gedeelde bibliotheek). Je ziet eerst hoeveel er nieuw komen en hoeveel bestaande vermeldingen iets missen. Per rol geldt dezelfde regel als bij *Ook aan de bibliotheek toevoegen*: staat het
  filament er nog niet in, dan komt het erin met wat de rol over het filament zegt (nooit de prijs of wat er over is); staat het er wel in, dan krijgt die vermelding alleen wat ze nog mist. Past een rol bij meer dan één vermelding
  (bijvulling én met spoel: een rol weet zelf niet of hij een bijvulling is, en zonder barcode valt er dan niet te kiezen), dan opent er een lijst met die rollen **bij naam**. Per rol zie je zijn eigen gegevens (gewicht, wat je betaalde, wat er over is, barcode)
  en daaronder de vermeldingen waar hij bij kan horen, met wat er bij het inlezen van de factuur is overgenomen: naam, filament-ID, SKU, richtprijs en barcode. Zo vergelijk je ze met de factuur en kies je welke het is, of sla je de rol over.
  De tekst van de factuurregel zelf wordt niet bewaard: de SKU en het filament-ID staan er zoals de factuur ze noemde, de kleur in het Engels (zie de factuurimport hierboven).
  Een keuze vult die vermelding aan met wat de rol erover weet (alleen wat nog leeg is) en geeft de rol de **barcode van die vermelding**, zodat hij nooit meer onduidelijk is. **Dat is het enige wat de knop aan een rol verandert, en alleen op jouw keuze**:
  prijs, wat er over is en notities blijven zoals ze zijn, een rol die al een barcode heeft of uit Spoolman of de Bambu-cloud komt houdt zijn barcode (en blijft dus onduidelijk), en een vermelding zonder barcode kan de rol er niet een geven
  (lees de factuur opnieuw in om hem op te halen). In de voorraad verandert er niets door: een rol met een andere barcode, maar van hetzelfde filament, is dezelfde soort (zie *Barcode uit de webshop*). Een rol zonder keuze wordt alleen gelezen. Er gebeurt niets voordat je op *Toepassen* drukt.
- **Bijdragen aan de centrale bibliotheek.** De knop *Bijdragen aan de centrale bibliotheek* (naast *Synchroniseren*) haalt de gedeelde bibliotheek op, zoekt de filamenten van
  jouw bibliotheek die daarin nog ontbreken (dezelfde regel als overal: SKU, barcode, filament-ID of naam met gewicht en diameter) en laat je kiezen wat je meestuurt. Daarna opent
  GitHub met een **issue** die al is ingevuld; **jij** verstuurt hem (een GitHub-account is nodig), de app stuurt zelf niets en heeft geen token. Meegestuurd worden de specificaties en de
  richtprijs; **notities en alles over je rollen blijven eruit**. Past de bijdrage niet in het adres (vanaf ongeveer 20 filamenten), dan toont de app de JSON in een tekstvak met een knop *Kopiëren* en opent *Open GitHub* het formulier met een leeg veld: plak de JSON daar zelf in.
  Een workflow (`library-contribution`) controleert de issue met dezelfde regels als de app en opent een pull request naar `beta` die alleen filamenten **toevoegt** (een bestaand filament wordt
  nooit gewijzigd, een bijdrage zonder nieuwe filamenten wordt gesloten) en die een beheerder beoordeelt. Wat is goedgekeurd, krijgt iedereen via *Synchroniseren* zodra `beta` is gepromoveerd naar `main`.
  De knop staat er alleen zolang `FILAMENT_LIBRARY_URL` de standaardwaarde heeft, omdat het formulier bij deze repository hoort. GitHub leest issueformulieren en workflows die op `issues` starten alleen van de **standaardbranch** van de repository: die moet `beta` zijn (Settings → Branches), anders werken formulier en workflow pas nadat `beta` naar `main` is gepromoveerd.
- **Exporteren en importeren (JSON).** *Exporteren (JSON)* downloadt de bibliotheek (`printpricing-filaments-JJJJ-MM-DD.json`, zonder id’s, met getallen als getallen,
  dus ook met de hand te bewerken). *Importeren (JSON)* leest zo’n bestand, controleert het helemaal met dezelfde regels als handmatig invoeren (één fout regel stopt alles en
  noemt het regelnummer) en laat eerst zien hoeveel nieuw, bijgewerkt en ongewijzigd is. Wat het bestand voor een bekend filament vermeldt, wordt overschreven; wat het niet vermeldt blijft, en er wordt **nooit iets verwijderd**. Zou een regel een filament een kopie van een ander maken, dan stopt de import met dat regelnummer.
- **Synchroniseren.** De knop *Synchroniseren* haalt de gedeelde bibliotheek op van GitHub en voegt op dezelfde manier toe en werkt bij (eerst een bevestiging met de aantallen). De
  **server** haalt het bestand op, niet de browser. Het adres staat in `FILAMENT_LIBRARY_URL` (standaard `library/filaments.json` van deze repository): alleen `https` op
  `raw.githubusercontent.com` of `gist.githubusercontent.com`, een doorverwijzing wordt niet gevolgd, het bestand mag hoogstens 2 MB zijn en het adres komt nooit uit een verzoek. Leeg zet de
  knop uit. De container moet GitHub kunnen bereiken; lukt dat niet, dan zegt de app dat de bron niet bereikbaar is.

**Nooit hetzelfde filament twee keer.** Eén regel bepaalt wanneer twee filamenten *hetzelfde* zijn: ze delen de **SKU**, of de **barcode**, of het **filament-ID** (bijvulling en met spoel
hebben hetzelfde ID, dus tellen die apart), of merk, materiaal, type, kleur, gewicht, diameter en bijvulling (hoofdletters en spaties tellen niet). Handmatig toevoegen, wijzigen, importeren,
synchroniseren, de factuur, een nieuwe rol en het terugzetten van een back-up gaan er allemaal doorheen: een kopie wordt geweigerd (*Dit filament staat al in de bibliotheek*), en schrijven
gebeurt onder een slot, zodat twee verzoeken tegelijk er niet toch twee van maken. Twee dubbele vermeldingen die er al stonden (uit een oudere versie) blijven bewerkbaar; alleen een *nieuwe* overeenkomst wordt geweigerd.

**Merk, materiaal en kleur kiezen.** Bij een nieuwe rol zijn *Merk*, *Materiaal* en *Kleur* keuzelijsten (zie *SpoolmanDB in de velden van een nieuwe rol* hieronder). *Merk* toont de merken die er al zijn (op rollen en in de
bibliotheek) en die van SpoolmanDB; staat een merk er nog niet bij, dan kies je *Nieuw merk…* en typ je de naam. **Er is geen apart paneel voor Bambu Lab meer:** ook Bambu Lab zit in die lijsten. Wat dat paneel uit de webshop
haalde, het winkel-ID van een kleur als **barcode**, het **filament-ID** en of het een **bijvulling** is, komt via de **factuurimport** (hierboven) in de bibliotheek en niet meer uit dit formulier. (De routes
`GET /api/bambu/products[/<soort>]` bestaan nog, maar het formulier gebruikt ze niet.)

**Een rol met de hand toevoegen.** Onder *Filament → Nieuwe rol* staat de keuze *Ook aan de bibliotheek toevoegen* (standaard aan, alleen bij een nieuwe rol). Staat het filament er nog niet in, dan komt het erin met wat de rol
over het filament zegt (merk, type, materiaal, kleur, kleurcode, barcode, gewicht, diameter, temperaturen; niet de prijs of wat er nog over is). Staat het er al in, dan krijgt dat filament wat het nog mist (een barcode, een kleurcode,
temperaturen), zonder iets te overschrijven. Dezelfde barcode is hetzelfde filament; zonder barcode dezelfde naam, hetzelfde gewicht en dezelfde diameter. Past de rol bij meer dan één vermelding (bijvulling én met spoel), dan blijft de bibliotheek ongemoeid.

De bibliotheek zit in de back-up (formaat 5; een oudere back-up laat haar leeg bij herstellen).

### SpoolmanDB in de velden van een nieuwe rol

In het formulier van een **nieuwe rol** (ook als je een onbekende barcode scant) komen de lijsten van [SpoolmanDB](https://github.com/Donkie/SpoolmanDB) in de
velden zelf, niet in een blok ernaast. SpoolmanDB is een lijst van filamenten van ruim tachtig merken, bijgehouden door een gemeenschap.

- Het **merkveld** (de keuzelijst) toont naast de merken van je eigen rollen en bibliotheek ook die van SpoolmanDB.
- **Materiaal** is ook een keuzelijst, met de materialen van het gekozen merk (die van SpoolmanDB en wat je er zelf al van hebt). Kent niemand het merk, dan staan alle materialen erin, de gangbare
  (PLA, PETG, ABS, …) eerst. Staat het jouwe er niet bij, kies dan *Ander materiaal…* en typ het.
- **Kleur** wordt een keuzelijst met de kleuren van dat merk en materiaal zodra het materiaal er een van SpoolmanDB is; tot dan is het het tekstveld dat het was, met een regel die zegt dat je eerst
  een materiaal kiest. Er staat één regel per gewicht en diameter, zodat een keuze precies zegt welke bedoeld is. Een kleur kiezen vult gewicht, diameter, kleurcode, temperaturen en *Nog over* in en zet
  onder het veld wat er is ingevuld, ook het gewicht van een lege spoel. Staat jouw kleur er niet bij, kies dan *Andere kleur…* en typ hem; die verandert niets anders. Wat je zelf nog invult is de **prijs**,
  want die kent SpoolmanDB niet, en de **barcode** is die van je scan. Alles blijft aanpasbaar.

- **Geen barcodes.** SpoolmanDB kent geen barcodes, dus een gescande barcode kun je er niet in opzoeken; je koppelt hem één keer aan een filament uit de
  lijst, en daarna werkt scannen gewoon via je eigen rollen en bibliotheek.
- **Nederlandse en Engelse namen.** Heb je het filament al onder een Nederlandse naam (*Basic Geel*) in je bibliotheek of voorraad, dan staat het in de lijst
  met *✓ al bij jou als Geel* en wordt het onder jouw naam ingevuld, met je richtprijs en je temperaturen: er komt geen tweede *Yellow* naast. Dat herkent de
  app aan de kleur, in beide talen (`colour_names.py`: *geel/yellow*, *lichtgrijs/light gray*, *pompoenoranje/pumpkin orange*, …), samen met merk,
  materiaal, gewicht en diameter; *Basic* telt niet mee omdat SpoolmanDB het niet in de naam zet. Een Nederlandse kleurnaam die de app niet kent,
  wordt niet herkend en dus ook niet per ongeluk gekoppeld. *Ook aan de bibliotheek toevoegen* vult zo een bestaande bibliotheekregel aan (barcode,
  kleurcode, temperaturen, de verwijzing naar SpoolmanDB) in plaats van een dubbele toe te voegen. Alleen bij **toevoegen** wordt zo losjes vergeleken:
  de strenge regel waarmee een back-up wordt teruggezet blijft zoals hij was, zodat een back-up met *Geel* én *Yellow* altijd terug kan.
- **Bron.** Het scherm noemt de bron (SpoolmanDB, MIT-licentie, © Donkie) met een link en de datum van de gegevens. Een rol of bibliotheekregel die zo is
  gemaakt bewaart het **SpoolmanDB-id** als verwijzing (bij het wijzigen van de rol staat het erbij); wijzig je daarna merk, materiaal, kleur, gewicht of
  diameter, dan is het een ander filament en vervalt de verwijzing.
- **Naar Spoolman.** Zet je zo'n rol of bibliotheekregel naar Spoolman (*Instellingen → Koppelingen*), dan gaan de **echte dichtheid** en het **gewicht van een
  lege spoel** uit SpoolmanDB mee (anders een ruwe dichtheid per materiaal en geen spoelgewicht), en het id als `external_id` van het filament, wat
  Spoolman daarvoor heeft. Een filament dat Spoolman al heeft (zelfde `external_id`, of dezelfde naam in een andere taal) wordt niet nog eens gemaakt.
- **Offline, en zelf te verversen.** Er komt een **momentopname** met de app mee (`backend/app/spoolmandb_data/`, met de MIT-licentie ernaast), dus het
  werkt vanaf de eerste start en zonder internet. Een nieuwere lijst haal je op onder *Instellingen → Filamenten → SpoolmanDB → Nu synchroniseren*
  (**alleen beheerders**, en **hooguit één keer per dag**: daarna is de knop uit en staat er vanaf wanneer het weer kan). Dat is het enige moment waarop de app
  contact opneemt, en alleen met GitHub: de lijst (`donkie.github.io`) en de licentie (`raw.githubusercontent.com`), met een vast adres, zonder redirects en met een
  grens aan grootte en wachttijd. Elke regel wordt gecontroleerd; er wordt **niets overgenomen** (en de dag telt niet) als de licentie niet meer de MIT-licentie van het
  project is, als de lijst onbruikbaar is of als er minder dan de helft van de huidige filamenten in zit (een mislukte download). Een mislukte poging gebruikt de dag
  niet op. Na afloop meldt de app hoeveel filamenten er nieuw zijn en hoeveel zijn vervallen. De gesynchroniseerde lijst staat in de database, is voor iedereen
  die een rol toevoegt dezelfde, en zit **niet in een back-up** (die is opnieuw op te halen; na een terugzetting geldt de meegeleverde lijst tot de volgende sync).
  Een filament dat uit de lijst verdwijnt, laat bestaande rollen en bibliotheekregels ongemoeid; alleen de dichtheid en het spoelgewicht die naar Spoolman gaan,
  kunnen dan niet meer worden opgezocht. De momentopname in de repository ververs je met `python scripts/sync_spoolmandb.py`, wat dezelfde controles doet en de
  bestanden deterministisch schrijft, zodat de wijziging als pull request leesbaar is.

## Groepen: bakken en opberglocaties

Een **groep** is de plek waar rollen liggen: een bak, plank, lade, droogbox, of de AMS van een printer. Een rol zit in hooguit één groep, en je kunt de lijsten op groep filteren. Met [Spoolman](#spoolman-optioneel) is een groep de **locatie** van een spoel: ze lopen mee.

- **Een rol in een groep zetten.** In het rolformulier staat het veld *Groep (bak of opberglocatie)*: kies een bestaande groep of typ een nieuwe naam, dan wordt die groep gemaakt. Meerdere rollen tegelijk: zet bij *Filament → Rollen* *Selecteren* aan,
  vink de rollen aan en kies *Naar groep…*. Eén rol kan ook met het mapje achter de rol. Een hele levering die je scant (*Filament → Scannen*) leg je in één keer in een groep met het veld *Leg in groep*. Hoofdletters maken niet uit: *bak a* en *Bak A* zijn dezelfde groep.
- **Het tabblad Groepen** (*Filament → Groepen*) toont elke groep met het aantal rollen en de grammen die erin liggen. Hier maak je een groep (*Nieuwe groep*, ook een lege, voor een bak die nog leeg staat), hernoem je hem, en open je de rollen erin met de loep.
  Een groep **verwijderen** kan pas als er geen rol meer in ligt (ook geen gearchiveerde): verplaats de rollen eerst. Zo komt een groep die Spoolman nog gebruikt nooit terug na het verwijderen.
- **Filteren op groep.** Bij *Voorraad* en bij *Rollen* staat onder *Filteren* het filter *Groep*, met *Zonder groep* voor rollen die nergens liggen. Bij *Voorraad* telt dan wat **in die groep** ligt: heb je drie rollen PLA zwart in twee bakken en kies je één bak,
  dan zie je alleen de rollen en de grammen in die bak. Zonder filter telt elke rol mee, ook een rol die in geen groep ligt. De groep is ook te zien op de rol en in de kolom *Groep* van de lijst, en je kunt erop sorteren.
- **Back-up.** Een back-up bevat de groepen (ook lege) en de groep van elke rol, op naam. Een back-up van vóór de groepen kan nog steeds worden teruggezet: de rollen liggen dan in geen groep.

## Spoolman (optioneel)

Gebruik je [Spoolman](https://github.com/Donkie/Spoolman) voor je spoelen, dan kan dat de **bron van de rollen en van wat er nog op zit** zijn, zodat je dat op één plek bijhoudt. Je vult het adres in als beheerder
onder *Instellingen → Koppelingen* (kaart *Spoolman*, veld *Adres van Spoolman*, met *Opslaan* en *Verbinding testen*), of je zet het in `.env` als `SPOOLMAN_URL=http://spoolman:8000`. Het moet het adres zijn waarop **de server van de app** Spoolman bereikt
(dat kan een ander zijn dan in je browser, bijvoorbeeld `http://spoolman:8000` in hetzelfde Docker-netwerk of `http://192.168.1.20:7912` met de poort die je naar buiten zette); `http` mag, zonder inlog of vraagteken, en een pad mag
als Spoolman erachter staat. Een leeg adres betekent: geen Spoolman, en alles blijft zoals het was. Staat het in `.env`, dan **gaat dat voor**: de app toont het dan alleen-lezen. Het adres staat **niet in een back-up** (het hoort bij
één netwerk) en alleen een beheerder kan het zien of wijzigen; de server doet met dit adres uitsluitend de vaste aanroepen onder `/api/v1/` van Spoolman en geeft van de test alleen het oordeel door. Spoolman heeft zelf geen inlog: zet het niet open op internet.

- **Synchroniseren** (*Instellingen → Koppelingen* en bovenaan *Filament*, alleen voor beheerders; iedereen ziet wanneer het voor het laatst gebeurde). De app leest alle spoelen uit Spoolman en maakt er elk een rol van,
  gekoppeld aan het spoolnummer van Spoolman: de volgende keer wordt die rol bijgewerkt, niet nog een keer toegevoegd. Merk, materiaal, kleur (naam en kleurcode), gewicht, prijs, diameter, temperaturen,
  opmerking en wat er nog op zit komen uit Spoolman; de *artikelnummer* van het filament wordt de barcode (rollen met dezelfde barcode tellen in de voorraad samen). Een spoel met een eigen prijs telt voor die prijs, anders geldt de prijs van het filament.
  **Prijzen worden overgenomen zoals ze in Spoolman staan en gelden hier als prijs excl. btw**, net als overal in de app.
- **Een rol uit Spoolman is van Spoolman.** Je past hem daar aan; hier kan je hem niet bewerken, archiveren of verwijderen (de volgende synchronisatie zou het terugzetten). Alleen de melding *bijna op* is van de app
  en blijft staan, en de **groep** verplaats je hier (zie *Groepen en locaties*). Een spoel die in Spoolman is gearchiveerd, wordt hier gearchiveerd; een spoel die uit Spoolman is verdwenen wordt hier **gearchiveerd, nooit verwijderd**, omdat opgeslagen berekeningen ernaar kunnen verwijzen.
- **Een rol staat hier één keer.** Stond een rol hier al omdat je hem met de hand invoerde, en leest de app daarna de spoel uit Spoolman die dezelfde rol is, dan wordt die rol **aan de spoel gekoppeld** en komt er geen tweede bij
  (de melding na het synchroniseren telt ze als *gekoppeld*). Dezelfde rol is: hetzelfde merk en dezelfde barcode (in Spoolman het artikelnummer), of zonder barcode hetzelfde merk, dezelfde naam (type en kleur) en hetzelfde materiaal,
  ongeacht hoofdletters. Eén rol hoort bij één spoel: heb je twee rollen van een soort en staat er één spoel in Spoolman, dan wordt de rol gekoppeld waarvan het gewicht het dichtst bij dat van de spoel ligt en blijft de andere een eigen rol.
  De gekoppelde rol houdt zijn plek in je 3D Modellen en zijn melding *bijna op*; merk, kleur, prijs, opmerking en wat er nog op zit komen vanaf dan uit Spoolman. Een gearchiveerde rol en een rol zonder naam of barcode worden nooit gekoppeld,
  en een rol die geen spoel in Spoolman is, blijft wat hij was. Stonden er al rollen dubbel van vóór deze regel (één met de hand, één uit Spoolman), dan verwijder of archiveer je zelf de rol zonder het label *Spoolman*.
- **Verbruik houdt Spoolman bij.** Zolang Spoolman gekoppeld is, kan je het filament van een 3D Model **niet afboeken**: de knop *Verbruik afboeken* is weg en de server weigert het ook. Spoolman krijgt het verbruik
  al van de printer, dus hier afboeken zou dezelfde grammen twee keer van de rol halen. Dat geldt voor alle rollen, ook voor een rol die je met de hand invoerde. Haal je het adres van Spoolman weg, dan boek je weer af als voorheen.
  Boekingen van vóór deze regel die Spoolman nog niet had gekregen, gaan nog mee bij de volgende synchronisatie (tot dan telt de app ze af van het gewicht dat Spoolman meldt); een melding die Spoolman voorgoed weigert
  (de spoel bestaat daar niet meer) wordt laten vallen.
- **Groepen en locaties.** Een groep (zie [Groepen](#groepen-bakken-en-opberglocaties)) is de **locatie** van een spoel in Spoolman. Bij het synchroniseren wordt de locatie van elke spoel de groep van zijn rol (een locatie die hier nieuw is, maakt een groep; de melding telt die),
  en een spoel zonder locatie is een rol zonder groep. Verplaats je hier een rol uit Spoolman naar een groep (of haal je hem eruit), dan wordt **eerst de locatie van de spoel in Spoolman** aangepast en pas daarna de rol hier; is Spoolman niet bereikbaar, dan blijft de rol waar hij was
  (er verschijnt een foutmelding) en verspringt er dus nooit een rol naar een andere groep dan in Spoolman. Hernoem je een groep waar rollen uit Spoolman in liggen, dan gaat de hele locatie in Spoolman in één keer mee. Dit is het enige dat de app van een spoel verandert, naast het aanmaken van spoelen en het melden van verbruik.
  **Een nieuwe groep komt ook in Spoolman**, ook als er nog geen rol in ligt: Spoolman kent een locatie alleen zolang er een spoel in zit, behalve op de pagina *Locations*, die een eigen lijst met namen bijhoudt (de instelling `locations`, naast de locaties van de spoelen). Een groep die je hier maakt, komt op die lijst, een groep die je hernoemt wordt daar hernoemd en een lege groep die je verwijdert gaat er weer af. Dat gebeurt eerst in Spoolman: is Spoolman niet bereikbaar, dan wordt de groep hier niet gemaakt, hernoemd of verwijderd (er verschijnt een foutmelding). Typ je bij een rol een nieuwe naam, dan wordt de groep eerst hier gemaakt en daarna aan Spoolman gemeld; is die dan niet bereikbaar, dan is de rol toch bewaard en zet *Groepen naar Spoolman* de naam later op de lijst. De app leest die lijst niet: een lege locatie die je in Spoolman zelf maakt, komt pas hier zodra er een spoel in zit.
  Een rol die je met de hand invoerde en die daarna aan zijn spoel wordt gekoppeld, houdt zijn groep als Spoolman geen locatie voor de spoel heeft; een locatie in Spoolman gaat voor. Een groep verplaatsen of hernoemen mag iedereen; de knoppen *Synchroniseren* en de pushes blijven voor beheerders.
- **Labels van Spoolman scannen.** Op de labels die Spoolman maakt (*Print* → QR-code) staat een QR-code met `WEB+SPOOLMAN:S-<nummer>`, of, als je bij Spoolman voor het adres koos, het adres van de spoel (`…/spool/show/<nummer>`). De scanner in de app (de scanknop naast het zoekveld van *Filament*, of een
  hardwarescanner die in het zoekveld typt en met Enter afsluit) herkent beide: de lijst toont dan **alleen die rol** (bij *Voorraad* de soort waar hij bij hoort), onder een blokje *Gescand: …* dat je met het kruisje of *Wis filters* weer weghaalt. Dat het adres bij een andere server hoort, maakt niet uit: alleen het nummer telt en de app roept er niets mee aan.
  Hoort het label bij een spoel die hier nog niet staat, dan zegt de app dat en vraagt hij je eerst te synchroniseren. Zo'n label is **nooit een barcode**: in het rolformulier wordt het niet als barcode bewaard, en in *Scannen* (een levering) wordt het genegeerd, want die rol staat er al. Een gewone barcode werkt als voorheen.
- **Groepen naar Spoolman.** De knop zet eerst de groepen die Spoolman nog nergens kent (ook lege) op zijn lijst met locaties, en zet de groep van elke gekoppelde rol als locatie in Spoolman, **waar Spoolman nog geen locatie voor de spoel heeft**. Een locatie die Spoolman al heeft (dezelfde of een andere) blijft zoals ze is, en er wordt niets gewist. Eerst zie je hoeveel spoelen het zijn. Je hebt dit zelden nodig,
  want een groep maken, hernoemen of verwijderen en een rol verplaatsen meldt het Spoolman direct; het is voor groepen en rollen die er al waren voordat dat zo ging, en voor een groep die niet gemeld kon worden. Hoogstens 300 per keer. *Rollen naar Spoolman* geeft de spoel die het maakt meteen de groep van de rol als locatie.
- **Bibliotheek naar Spoolman.** De knop zet de filamenten van de [filamentbibliotheek](#filamentbibliotheek) in Spoolman, zodat je daar alleen nog een spoel hoeft toe te voegen (en die komt met de volgende synchronisatie hier). Eerst zie je
  hoeveel er worden aangemaakt. Merken die Spoolman nog niet kent worden aangemaakt; een filament dat Spoolman al heeft (zelfde merk en artikelnummer, of zelfde merk, naam en materiaal) blijft **ongemoeid**, en deze knop verwijdert of overschrijft in Spoolman
  **nooit iets** (alleen *Gelijke filamenten samenvoegen*, hieronder, kan een dubbel filament verwijderen). De kleur (met het type ervoor) wordt de naam, barcode (anders SKU) het artikelnummer en de richtprijs de prijs. Spoolman eist een dichtheid: de app neemt een gangbare waarde per materiaal
  (PLA 1,24, PETG 1,27, ABS 1,04, ASA 1,07, TPU 1,21, PC 1,20, PA 1,14), die alleen gebruikt wordt om gram in meters om te rekenen. Per keer worden hoogstens 300 filamenten aangemaakt; de melding zegt of je het nog een keer moet doen.
  Let op: dit zijn **filamenten** (in Spoolman onder *Filaments*), geen **spoelen**; de pagina *Spools* blijft leeg tot je daar een spoel toevoegt of *Rollen naar Spoolman* gebruikt.
- **Rollen naar Spoolman.** De knop maakt in Spoolman een **spoel** van elke rol die je hier met de hand invoerde (niet gearchiveerd, met naam of barcode): het filament wordt gezocht of aangemaakt zoals hierboven, de spoel krijgt het gewicht dat er nog op zit
  en de prijs, en de rol wordt meteen aan die spoel gekoppeld, zodat de volgende synchronisatie hem bijwerkt in plaats van er een tweede van te maken. Heeft Spoolman de rol al als spoel (een spoel waar hier nog geen rol aan hangt, zie *Een rol staat hier één keer*),
  dan wordt de rol daaraan gekoppeld en wordt er **geen tweede spoel** gemaakt; de bevestiging noemt dat aantal apart. Elke rol wordt apart vastgelegd: gaat het halverwege mis, dan blijven de al gekoppelde
  rollen gekoppeld en maakt een tweede run ze niet opnieuw aan. Daarna komen merk, type en kleur van de rol uit Spoolman (het type komt daar vóór de kleur in de naam te staan). Hoogstens 300 spoelen per keer.
- **Het Bambu Lab-ID (`bambulab_id`).** Bambu Lab geeft elke kleur een eigen nummer (10204 is Hot Pink); het staat op je factuur en in de bibliotheek (als *Filament-ID*). Een rol heeft er nu ook een: het veld *Bambu Lab-ID* in het rolformulier. Het wordt
  ingevuld bij een rol die je kiest uit de bibliotheek, bij een barcode die de bibliotheek kent (ook bij een levering), bij een rol uit de Bambu cloud, en bij elke nieuwe Bambu Lab-rol waarvan de bibliotheek het nummer van die kleur kent (de naam mag Nederlands of Engels zijn). Het
  nummer geldt alleen voor Bambu Lab, en alleen als het een gewoon getal is; hebben twee kleuren in de bibliotheek hetzelfde type en dezelfde naam maar een ander nummer, dan wordt er niets geraden.
  In Spoolman gaat het naar een **extra veld met de naam `bambulab_id`**, dat je zelf aanmaakt in Spoolman (*Settings → Extra Fields*), bij **Filament** en bij **Spool**, met type *Text* (een getal mag ook). Zolang dat veld er niet is, stuurt de app niets en zegt de melding bij *Bibliotheek naar Spoolman* welk veld ontbreekt.
  *Bibliotheek naar Spoolman* zet het nummer op elk filament dat Spoolman al heeft en dat die bibliotheekkleur is (de naam in beide talen, of hetzelfde nummer), en daarna op elke spoel van die filamenten, mits er nog **geen** ID staat: wat er al staat wordt nooit overschreven.
  Eerst zie je hoeveel filamenten en spoelen het worden. Een nieuw filament of een nieuwe spoel krijgt het nummer meteen mee, ook via *Rollen naar Spoolman*. Bambu Lab-filamenten waarvan de bibliotheek het nummer niet kent, blijven leeg; de melding telt ze. Een factuur importeren leert het. De sync leest het veld terug in de rol (dat van de spoel, anders dat van het filament); een rol die je hier
  typte en die zijn spoel blijkt te zijn, houdt zijn nummer als Spoolman er geen heeft. Een rol die uit Spoolman komt kun je hier niet aanpassen (ook niet zijn ID): dat doe je in Spoolman. Het ID zit in de back-up; een bestand van voor dit veld komt terug zonder.
- **Gelijke filamenten samenvoegen.** Na een paar facturen en synchronisaties bestaat één filament soms onder twee namen: *Geel* en *Yellow*, *Basic Grijs* en *Gray*. De knop zoekt ze en geeft ze **één naam, de Engelse** (zoals SpoolmanDB en Spoolman het noemen en zoals de app een nieuwe kleur al bewaart). Twee filamenten zijn hetzelfde als merk en
  materiaal gelijk zijn en type en kleur dezelfde woorden zijn in beide talen (*Basic* telt niet mee), **of** als ze hetzelfde Bambu Lab-ID hebben. Hebben ze een **verschillend** ID, dan zijn het twee filamenten, ook al heten ze hetzelfde. Staan er Engelse namen tussen, dan blijft de naam die de meeste hebben (bij gelijkstand de kortste: *Gray*, zoals SpoolmanDB);
  anders wordt het de Engelse vertaling. **Je ziet eerst de lijst** van wat er verandert (per regel waar: Spoolman, Rol of Bibliotheek), en pas na je bevestiging gebeurt precies dat.
  **In Spoolman worden dubbele filamenten echt samengevoegd, en dat is niet terug te draaien.** Zijn twee filamenten daar hetzelfde, dan gaan de spoelen van het ene (ook gearchiveerde) naar het andere en wordt het lege filament in Spoolman **verwijderd**. Het filament dat blijft is dat met een NFC-tag, anders dat dat uit SpoolmanDB komt (`external_id`), anders dat met de meeste spoelen (dan verhuizen er het minst), anders het oudste. Het
  neemt over wat het zelf nog niet had (artikelnummer, kleurcode, temperaturen, prijs, gewichten, opmerking en de extra velden, zoals `bambulab_id`) en **overschrijft nooit iets**. Het krijgt de gekozen naam.
  Dat gebeurt alleen bij filamenten die **hetzelfde product** zijn: hebben beide een diameter, een gewicht van het filament of een gewicht van een lege spoel en verschillen die, of zijn het twee verschillende SpoolmanDB-filamenten, of hebben beide een tag, dan worden ze alleen hernoemd en blijven ze twee. Een gewicht dat maar één van de twee heeft is geen bezwaar.
  **Een filament wordt pas verwijderd als Spoolman, na het verhuizen opnieuw ingelezen, er geen enkele spoel meer aan heeft** (anders blijft het staan en meldt de melding hoeveel, en de volgende keer wordt het opnieuw geprobeerd), en wat verwijderd wordt staat met al zijn gegevens in het logboek van de app, zodat je het opnieuw kunt aanmaken. Heeft Spoolman meer spoelen dan de app inleest (5000), dan wordt er in Spoolman alleen hernoemd.
  De rollen hier krijgen de naam ook, behalve een rol die uit Spoolman komt: die volgt met de volgende synchronisatie (de spoel houdt zijn nummer, dus de rol blijft dezelfde). Een Bambu Lab-rol zonder ID krijgt in dezelfde run het ID dat de bibliotheek ervoor kent. Twee bibliotheek-entries die daarna hetzelfde zijn, worden **één entry**: de oudste blijft en neemt over wat de ander meer had (SKU, barcode, filament-ID, temperaturen, richtprijs). Zou dat de oudste een kopie maken van een derde entry, dan gebeurt het niet (de melding telt dat),
  zodat een back-up van de bibliotheek altijd terug te zetten blijft. Een refill en een spoel blijven twee entries. Hoogstens 300 filamenten per keer in Spoolman (hernoemd of weggevoegd); de melding zegt of je het nog een keer moet doen. Alleen voor beheerders, en alleen met Spoolman.
- **Labels van Spoolman printen.** Op *Filament → Rollen* kies je rollen (de knop *Selecteren*) en dan *Labels printen*. Je kiest een **labelontwerp**: dat zijn de ontwerpen die je in Spoolman maakte (*Labelontwerpen*). Een beheerder importeert ze eerst met *Ontwerpen importeren uit Spoolman* in dat scherm (en weer opnieuw als je in Spoolman iets wijzigt: een ontwerp met hetzelfde id wordt vervangen, er wordt niets verwijderd). Daarna werkt het ook als Spoolman even uit staat, behalve het ophalen van de spoel zelf: elk label zegt wat Spoolman nu zegt. Alleen rollen die uit Spoolman komen (ze hebben een Spoolman-nummer) krijgen een label; de andere worden overgeslagen en dat zie je.
  Een ontwerp bestaat uit vier soorten onderdelen: een **QR-code**, **tekst** met velden zoals `{filament.name}`, het **kleurvlak** van het filament en een **rechthoek**. Wat de app niet kent, laat ze weg en de melding zegt hoeveel. Het logo midden in de QR-code tekent de app niet; de code leest ook zonder. Het ontwerp voor een **filament** (in plaats van een spoel) geeft één label per filament, ook als je meer rollen ervan kiest. Je kiest 1 tot 10 exemplaren en hoogstens 100 labels per opdracht; je ziet het aantal vóór je op *Printen* drukt.
  **Printen** gaat in één opdracht rechtstreeks naar de labelprinter, zonder het printvenster van je telefoon. Het adres van de wachtrij vul je als beheerder in onder **Instellingen → Koppelingen → Labelprinter** (met **Verbinding testen**; het label bovenaan de kaart laat zien of de wachtrij antwoordt), of je zet `LABEL_PRINTER_URL` in `.env` (dat wint, en is dan alleen te lezen). Het adres is de wachtrij, bijvoorbeeld `http://192.168.1.50:8631/printers/DYMO` van de DYMO AirPrint-server (de container van de app moet die kunnen bereiken, ook als hij in een ander VLAN staat). Zonder dat adres kun je de **PDF downloaden**. Is het label in de printer een andere maat dan het ontwerp (een liggend ontwerp van 55 × 25 mm op een staand label van 25 × 54), zet dan `LABEL_PAGE_MM=25x54`: het ontwerp wordt erop gedraaid, en kleiner gemaakt als het niet past. Komt het label ondersteboven uit, zet dan `LABEL_ROTATION=270`.
- **De bibliotheek blijft.** Spoolman vervangt de bibliotheek niet: zonder `SPOOLMAN_URL` werkt alles als voorheen, en de bibliotheek (GitHub-sync, factuurimport, bijdragen) kan ernaast blijven bestaan.
- **Back-up.** Een back-up bevat het spoolnummer van elke rol uit Spoolman, zodat een teruggezette rol gekoppeld blijft (en het Bambu Lab-ID van elke rol); de groepen staan er ook in (zie *Groepen*). De wachtrij met eerdere boekingen die nog naar Spoolman moeten zit er niet in (werk in uitvoering).

## Bambu Lab Filament Manager (optioneel)

Gebruik je geen Spoolman, maar wel Bambu Studio of Bambu Handy? Dan kunnen je rollen uit de **Filament Manager van Bambu Lab** komen: de spoelen die je Bambu-account in de Bambu-cloud bijhoudt (Bambu-spoelen met een RFID-chip
komen er via de AMS vanzelf in, andere voeg je in Studio of Handy toe). De app leest die spoelen en houdt het verbruik dat je afboekt ook daar bij, zodat Studio, Handy en de app hetzelfde laten zien.

> **Let op: dit is geen officiële koppeling.** Bambu Lab biedt hier geen API voor. De app gebruikt dezelfde aanroepen als Bambu Studio (waarvan de broncode openbaar is), en Bambu kan die zonder aankondiging veranderen
> of afschermen. Gebeurt dat, dan geeft de app een duidelijke foutmelding en blijven je rollen staan zoals ze waren; er wordt nooit een rol verkeerd ingevuld. De aanmelding verloopt na ongeveer **drie maanden** (Bambu biedt geen manier om haar te verlengen):
> daarna meld je je opnieuw aan.

**Eén bron tegelijk.** De Filament Manager wordt alleen gebruikt als bovenaan *Instellingen → Koppelingen* de bron **Bambu Lab-cloud** is gekozen (zie [Koppelingen](#koppelingen-api-sleutels-en-webhooks)).
Is daar *Spoolman en HaspelSync* gekozen, dan blijft je aanmelding bewaard maar wordt ze niet gebruikt: er wordt niet gesynchroniseerd, niets teruggeschreven en een rol uit de cloud is dan een rol zoals elke andere.

- **Aanmelden** (alleen beheerders): *Instellingen → Koppelingen*, kaart *Filament Manager van Bambu Lab*. Vul het e-mailadres (of telefoonnummer) en het wachtwoord van je Bambu-account in en kies de regio (*Wereldwijd* of *China*).
  Meestal stuurt Bambu Lab dan een **code per e-mail**; vul die in (hij is ongeveer tien minuten geldig, *Nieuwe code sturen* vraagt een nieuwe). Gebruikt je account een **authenticator-app**, dan vul je de code uit die app in.
  Het wachtwoord gaat **alleen naar Bambu Lab** en wordt **nooit bewaard of gelogd**. Wat de app bewaart is het toegangsbewijs (token) dat Bambu teruggeeft: **versleuteld**, nooit meer getoond, **niet in een back-up**.
  Verander je `SESSION_SECRET`, dan is het niet meer te lezen en meld je je opnieuw aan. De kaart laat zien met welk account je bent aangemeld en tot wanneer.
- **Synchroniseren** (*Instellingen → Koppelingen* en bovenaan *Filament*, alleen voor beheerders; iedereen ziet wanneer het voor het laatst gebeurde). De app leest alle spoelen en maakt er elk een rol van, gekoppeld aan het spoelnummer in de cloud:
  de volgende keer wordt die rol bijgewerkt, niet nog een keer toegevoegd. Een spoel die uit de cloud is verdwenen wordt hier **gearchiveerd, nooit verwijderd** (opgeslagen berekeningen kunnen ernaar verwijzen); komt hij terug, dan staat hij weer op de plank.
- **Wat Bambu bijhoudt en wat de app bijhoudt.** De cloud kent het **merk, materiaal, de productlijn** (*Basic*, *HF*, *Matte*), **de kleurcode, het volle gewicht en wat er nog op zit**. Die komen bij elke synchronisatie uit de cloud;
  zolang je bent aangemeld kan je ze hier niet wijzigen (pas ze aan in Studio of Handy), en een rol uit de cloud kan je hier niet archiveren of verwijderen. De cloud kent **geen kleurnaam, prijs, barcode, diameter of temperaturen**:
  die vult de app één keer in als de rol hier wordt aangemaakt en zijn daarna van jou: je bewerkt ze zoals bij elke rol, en een synchronisatie laat ze staan. Dat geldt ook voor de **notities** (een notitie uit Studio komt alleen mee bij het aanmaken) en de melding *bijna op*.
  Waar komt dat eerste invullen vandaan? (1) Een Bambu-spoel met RFID-chip draagt een artikelcode (*A00-K0*); staat er in de [filamentbibliotheek](#filamentbibliotheek) een regel van hetzelfde merk waarvan de SKU daarmee begint, dan komen de **kleurnaam, de richtprijs, de barcode**,
  de diameter en de temperaturen uit die regel. Een Bambu Lab-factuur importeren is dus de snelste manier om je prijzen goed te hebben. (2) Anders zoekt de app in [SpoolmanDB](#spoolmandb-in-de-velden-van-een-nieuwe-rol) het filament met hetzelfde merk, materiaal en dezelfde kleurcode
  (de Engelse kleurnaam, de diameter en de temperaturen). (3) Anders wordt de kleurcode de naam (*#FF6A13*), zodat twee kleuren nooit één soort worden. **Een prijs die niet uit de bibliotheek komt is 0**: vul hem in bij de rol, anders telt het filament in een berekening niet mee.
- **Een rol staat hier één keer.** Stond een rol hier al omdat je hem met de hand invoerde, dan wordt hij aan de spoel **gekoppeld** en komt er geen tweede bij. Dezelfde rol is: hetzelfde merk en materiaal, dezelfde productlijn (of een van beide heeft er geen)
  en dezelfde kleur: dezelfde kleurcode, of zonder kleurcode dezelfde kleurnaam (*Zwart* is *Black*). Eén rol hoort bij één spoel; bij twee kandidaten gaat de rol met het gewicht dat het dichtst bij dat van de spoel ligt voor. De gekoppelde rol houdt zijn plek in je 3D Modellen,
  zijn prijs, kleurnaam, notities en melding; merk, materiaal, kleurcode en gewichten komen vanaf dan uit de cloud.
- **Verbruik afboeken schrijft terug.** Bambu haalt zelf **niets** af van een spoel zonder RFID-chip (en een Bambu-spoel alleen via de AMS, terwijl Studio of Handy draait). Daarom boek je het verbruik van een 3D Model hier af zoals altijd (*Verbruik afboeken*),
  en zet de app het nieuwe restgewicht van elke rol uit de cloud **ook in de cloud**. Dat gebeurt meteen na het afboeken; neemt de cloud het niet aan (niet bereikbaar, aanmelding verlopen), dan staat het in een wachtrij en stuurt de volgende synchronisatie het eerst door.
  Tot dan telt de app het af van het gewicht dat de cloud meldt, zodat je voorraad niet terugspringt. Bovenaan *Filament* en op de kaart zie je hoeveel er nog moet worden gemeld. Is een spoel inmiddels uit de cloud verdwenen, of weigert Bambu de wijziging als ongeldig,
  dan vervalt die melding. Een rol die je hier met de hand invoerde (geen spoel in de cloud) boek je alleen hier af. De cloud rekent in hele grammen.
- **Afmelden** vergeet het token; je rollen blijven staan en houden hun koppeling, en kan je daarna bewerken zoals elke rol. Meld je je later met hetzelfde account aan, dan worden ze weer bijgewerkt (en gaat wat nog in de wachtrij stond alsnog mee).
- **Back-up.** Een back-up bevat het spoelnummer van elke rol uit de cloud, zodat een teruggezette rol gekoppeld blijft. Het account, het token en de wachtrij zitten er niet in.
- **Live: wat de printer nu doet.** Is de Bambu Lab-cloud de gekozen bron en ben je aangemeld, dan vult de Bambu-cloud de kaart *Nu in de printer* bovenaan *Printers*: de toestand, de naam van de print, de voortgang met de laag,
  de resterende tijd en wanneer hij klaar is, en per slot van de AMS (en de externe spoelhouder als daar iets in zit) het materiaal, de kleur en wat erop zit, plus per AMS de luchtvochtigheid, de temperatuur en een lopende droogbeurt.
  Kies daarvoor bij een printer onder *Printers* welke **Bambu Lab-printer** het is: de lijst komt uit je Bambu-account (alleen naam en serienummer; de toegangscode en het IP-adres van de printer worden niet gelezen). Is HaspelSync wel ingesteld, dan gaat HaspelSync voor.
  - **Hoe.** Een printer meldt zijn toestand via MQTT, en de Bambu-cloud geeft die meldingen door aan wie met het account is aangemeld; zo lezen ook Bambu Handy en Home Assistant een printer van afstand. De app maakt daarvoor een versleutelde verbinding met
    `us.mqtt.bambulab.com` (regio China: `cn.mqtt.bambulab.com`) op **poort 8883**, met hetzelfde token; de server moet die poort naar buiten mogen gebruiken. De printer moet met de Bambu-cloud verbonden zijn (in alleen LAN-modus komt er niets binnen).
  - **Alleen lezen.** De app stuurt de printer nooit een opdracht; het enige bericht is het verzoek om een volledige melding, dat elke app stuurt die meeleest. Ook dit is **geen officiële koppeling**: elk veld wordt gecontroleerd en begrensd, en een melding die niet klopt wordt genegeerd.
  - **Alleen terwijl je kijkt.** De verbinding gaat open als iemand *Printers* opent en sluit anderhalve minuut nadat niemand meer kijkt; de pagina vraagt elke 5 seconden opnieuw zolang hij open staat. Er wordt niets van bewaard. De eerste seconden zie je *Verbinden … wachten op de printer*.
  - **Welke rol in een slot zit.** Een Bambu-spoel herkent de app aan zijn **RFID-chip** (bij het synchroniseren bewaart de app daarvan alleen een hash, nooit het nummer van de chip); een andere spoel aan de plek waar de Filament Manager hem het laatst zag, als het materiaal klopt.
    Dan zie je de naam en het gewicht van **je rol** (met wat je hebt afgeboekt). Nooit op kleur gegokt: is het geen rol uit je Filament Manager, dan zie je wat de AMS zelf meldt, met zijn **schatting** van wat er nog op zit als hij die geeft. In de filamentkeuze van een 3D Model staan
    de slots ook (*In de printer: naam*); een slot dat een rol is, wordt precies die rol.
  - **Als het niet werkt.** *De printer heeft nog niets gemeld*: staat hij aan en is hij met de cloud verbonden? *Geen verbinding met de Bambu-cloud (MQTT, poort 8883)*: de server mag die poort niet bereiken. *De aanmelding … is verlopen*: meld je opnieuw aan.
- **Als het niet werkt.** *Bambu Lab hield het verzoek tegen* is de beveiliging tegen bots van Bambu: probeer het later opnieuw. *De aanmelding bij Bambu Lab is verlopen*: meld je opnieuw aan (je rollen blijven staan).
  *De Bambu-cloud gaf een antwoord dat deze app niet begrijpt*: Bambu heeft waarschijnlijk iets veranderd; meld het in een issue. De app wacht hoogstens 5 seconden op de verbinding en 20 seconden op een antwoord, volgt geen doorverwijzing
  en praat alleen met `api.bambulab.com` en `bambulab.com` (of `.cn` voor de regio China), en voor het live overzicht met de MQTT-server van Bambu (zie *Live* hierboven). De server moet daarvoor internet hebben.

## HaspelSync (optioneel)

[HaspelSync](https://github.com/Rdiger-36/HaspelSync) koppelt Bambu Lab-printers aan Spoolman: het leest wat de AMS van een printer bevat en boekt na elke print het verbruik. Met deze koppeling laat de pagina *Printers*
zien **wat een printer nu print en welk filament erin zit**. De app **leest alleen** uit HaspelSync; er wordt daar niets door gewijzigd. De koppeling staat los van de [Spoolman-koppeling](#spoolman-optioneel) van deze app: HaspelSync praat zelf met Spoolman,
en de grammen die je bij een slot ziet zijn wat Spoolman via HaspelSync meldt.
HaspelSync wordt alleen gebruikt als bovenaan *Instellingen → Koppelingen* de bron **Spoolman en HaspelSync** is gekozen. Is daar de **Bambu Lab-cloud** gekozen, dan blijven adres en sleutel bewaard maar wordt HaspelSync niet gevraagd,
en vult de [Filament Manager van Bambu Lab](#bambu-lab-filament-manager-optioneel) dezelfde kaart (zie daar *Live*).

**Instellen** (alleen beheerders): *Instellingen → Koppelingen*, kaart *HaspelSync*. Zonder adres is er geen HaspelSync en blijft alles zoals het was.

- **Adres.** Het adres waarop **de server van de app** HaspelSync bereikt, bijvoorbeeld `http://haspelsync:4000` in hetzelfde Docker-netwerk of `http://192.168.1.20:4000`; `http` mag, zonder inlog of vraagteken. HaspelSync controleert de naam
  waaronder het wordt aangesproken: een **IP-adres, `localhost` en een naam die op `.local` eindigt** werken zonder meer, **elke andere naam (ook `haspelsync` in een Docker-netwerk) moet in HaspelSync onder *Network access → Allowed host names* staan**,
  anders antwoordt het met 403 en zegt de app dat ook. Staat het adres in `.env` als `HASPELSYNC_URL`, dan **gaat dat voor** en toont de app het alleen-lezen.
- **API-sleutel.** Maak in HaspelSync onder *Network access* een API-sleutel (hij begint met `ams_`) en vul hem in. **Een sleutel van HaspelSync kan daar alles** (ook instellingen wijzigen en de service herstarten; er zijn geen
  alleen-lezen sleutels), dus maak er een alleen voor deze app en trek hem in als je hem niet meer gebruikt. De app bewaart hem **versleuteld**, laat hem **nooit meer zien**, zet hem **niet in een back-up** en gebruikt hem alleen voor `GET`-aanroepen
  naar vier vaste routes van HaspelSync (de lijst met printers, de status, de lopende print en de slots); een doorverwijzing wordt niet gevolgd, omdat de sleutel dan mee zou gaan. Laat je het veld bij het opslaan leeg, dan blijft de sleutel;
  *Sleutel verwijderen* haalt hem weg. **Wijzig je het adres, dan vervalt de opgeslagen sleutel**, tenzij je er meteen een nieuwe bij typt: anders kon een beheerder het adres op een eigen server zetten en de sleutel daar laten bezorgen.
  Zet je de sleutel in `.env` (`HASPELSYNC_API_KEY`), dan hoort daar ook `HASPELSYNC_URL` bij (anders start de app niet) en gaat de sleutel alleen naar dat adres. Verander je `SESSION_SECRET`, dan is de opgeslagen sleutel niet meer te lezen: typ hem opnieuw.
  Gaat het adres over `http`, dan reist de sleutel onversleuteld over je eigen netwerk; dat is jouw keuze, net als bij Spoolman.
- **Verbinding testen** vraagt HaspelSync met het opgeslagen adres en de sleutel om de lijst met printers en meldt hoeveel het er kent.
- **Een printer koppelen.** Open bij *Printers* een printer en kies bij *HaspelSync-printer* welke printer van HaspelSync het is (de lijst komt uit HaspelSync; het serienummer wordt bewaard). Eén printer van HaspelSync hoort bij **hoogstens één** printer
  hier; een serienummer dat al bij een andere printer hoort (ook een gearchiveerde) wordt geweigerd, met de naam van die printer. Het serienummer staat **wel in een back-up** (het is een eigenschap van de printer), het adres en de sleutel niet.
- **Wat je ziet.** Bovenaan de pagina *Printers* staat per gekoppelde printer (niet gearchiveerd) een kaart *Nu in de printer*: de toestand (stand-by, voorbereiden, bezig met printen, gepauzeerd, klaar, mislukt, geannuleerd) of *Niet verbonden*, de naam van de print, een
  voortgangsbalk met de laag (*Laag 38 van 150*), de resterende tijd en wanneer hij klaar is, en per slot van de AMS en de externe spoelhouder: de kleur, het materiaal en de naam, **hoeveel gram er nog op zit** (met een balk), welk slot **in gebruik** is, en
  hoeveel van een slot deze print nodig heeft en al heeft gebruikt. Een slot dat niet aan een spoel in Spoolman is gekoppeld, zegt dat (er is dan geen gewicht). Daaronder staan per AMS de luchtvochtigheid, de temperatuur en een lopende droogbeurt. De pagina vraagt het elke
  **5 seconden** opnieuw zolang hij open staat en stopt daarmee zodra je de pagina verlaat of het tabblad op de achtergrond staat; de server onthoudt een antwoord **4 seconden**, zodat tien schermen HaspelSync niet vaker lastigvallen dan één. Een printer waar HaspelSync
  geen antwoord voor heeft (onbekend serienummer, niet bereikbaar) krijgt een kaart met de reden; is het adres zelf het probleem, dan wordt voor de andere printers niet apart gevraagd. Iedereen die is ingelogd ziet de kaarten, alleen beheerders zien het adres en stellen het in.
- **Filament uit de printer kiezen in een 3D Model.** Is HaspelSync gekoppeld en hoort er minstens één printer bij, dan staat in de keuzelijst van elke filamentregel van een 3D Model, onder *Handmatig* en de soorten uit je voorraad, per printer een groep **In de printer: *naam***
  met wat er nu in de slots zit (*A1 · PLA Rood · 613 g*; een slot dat wordt gebruikt zegt dat; lege slots staan er niet in). De printers die in de berekening voorkomen staan bovenaan; is een printer niet verbonden, dan staat dat in de naam van de groep (het is dan wat het laatst bekend was).
  Kies je een slot, dan wordt de regel ingevuld: (1) hoort het slot bij een **spoel van Spoolman die deze app als rol heeft** (*Instellingen → Koppelingen → Spoolman → Synchroniseren*), dan wordt het **precies die rol**, met haar prijs; (2) anders de **soort uit je voorraad met hetzelfde materiaal en de kleur die er het dichtst bij ligt**
  (dezelfde regel als bij een gesliced bestand: een kleur die te ver afligt telt niet); (3) past niets, dan blijft de regel **handmatig**, met de naam en de kleur uit de printer en een **lege prijs**, en zegt een melding dat je het gewicht en de prijs zelf invult. Er wordt nooit gegokt.
  Het gewicht neemt de keuze niet over: dat staat in je gesliced bestand of typ je zelf. HaspelSync wordt pas gevraagd als de berekening al openstaat en nooit afgewacht: is het traag of weg, dan opent de berekening gewoon en ontbreekt de groep.
- **Wat er van HaspelSync binnenkomt.** Alleen de velden die op het scherm staan, elk gecontroleerd en begrensd (een onbegrijpelijk antwoord geeft een ontbrekend veld, geen fout). Tags en chip-ID's van spoelen, het adres van Spoolman en het IP-adres en de toegangscode
  van de printers komen **nooit** in de app (de laatste twee worden niet eens opgevraagd). De lagen tellen zoals HaspelSync ze zelf toont: het totaal is de hoogste laag van het gesliced bestand plus één, en de teller loopt er niet overheen.
- **Als het niet werkt.** *HaspelSync weigert het adres …* is de 403 hierboven (naam bij *Allowed host names* zetten of het IP-adres gebruiken). *HaspelSync weigert de API-sleutel* is een 401: maak er in HaspelSync een nieuwe aan. *HaspelSync is niet bereikbaar*: controleer
  het adres en of de container draait (de app wacht hoogstens 3 seconden op de verbinding en 8 seconden op het antwoord). *HaspelSync kent geen printer met serienummer …*: het serienummer klopt niet met dat in HaspelSync (kies het opnieuw in de lijst).

## Back-up in de app

*Instellingen → Beheer → Back-up → Maak back-up* maakt een back-up van al je gegevens als één JSON-bestand (`printpricing-manual-JJJJ-MM-DD-UUMMSSZ.json`, de tijd in UTC; met *Printbestanden (STL/3MF) meenemen* is het een ZIP-bestand, zie hieronder)
en **bewaart hem op de server**, naast de automatische, in `DATA_PATH/backups/auto` (de map `DATA_PATH` uit `.env`, en daarin `backups/auto`; in Home Assistant de datamap van de app). Er wordt niets gedownload:
dat doe je daarna met het downloadicoon in *Back-ups op de server* (hieronder), waar hij bovenaan staat. Kan de server hem niet bewaren (bijvoorbeeld een volle schijf), dan zegt de kaart waarom. In het bestand:
je instellingen (thema, taal, btw, afronding, stille uren, bedrijfsgegevens…), printers, energietarieven, verpakkingen, onderdelen, accessoires, de filamentbibliotheek, filamentrollen,
berekeningen (met hun nummers), verkoopitems met hun foto's, klanten, bestellingen met hun factuurnummers, bewaarde factuur-PDF’s en labels van de vervoerder, het factuursjabloon en het logo, op wens ook de geüploade printbestanden (groter). **Niet** in het bestand: gebruikers en uitnodigingen, passkeys, herstelcodes, het wachtwoord
met zijn authenticatorgeheim en meldingsaanmeldingen. Het zijn sleutels of horen bij één apparaat; een bestand dat je kunt
mailen of bewaren mag de app niet kunnen openen. Na herstellen op een lege installatie log je dus gewoon in met je passkey.

*Herstellen uit back-up…* kiest zo'n bestand, controleert het eerst helemaal (met dezelfde regels als handmatig invoeren; de
berekeningen worden opnieuw uitgerekend, een aangepast totaal in het bestand telt dus niet, en printbestanden worden opnieuw
gelezen en tegen hun controlesom gehouden) en laat zien wat er terugkomt. Pas na jouw bevestiging **vervangt** het alles wat er
nu staat, in één keer: lukt iets niet, dan verandert er niets. Een bestand uit een nieuwere versie van de app wordt geweigerd; een back-up van een oudere versie (zonder bestellingen) werkt
nog steeds en laat de bestellingen dan leeg. Het volgende bestel- en factuurnummer gaat door na de hoogste uit de back-up.

**Met printbestanden is het een ZIP-bestand** (`printpricing-manual-JJJJ-MM-DD-UUMMSSZ.zip`): elk STL- of 3MF-bestand staat er los in, onder `files/` met zijn eigen naam (heten twee modellen hetzelfde, dan krijgt de tweede ` (2)`), en `backup.json`
bevat de rest, met per model een verwijzing (`archive_path`) en zijn controlesom. Je kunt het ZIP-bestand dus gewoon openen om een model terug te halen. Een back-up zonder printbestanden blijft één JSON-bestand, en een JSON-back-up
van een eerdere versie (met de modellen er inline in) kan nog steeds worden teruggezet.

**Je ziet wat er gebeurt.** Bij het maken van een back-up toont de kaart dat de server hem samenstelt, en daarna naast de knoppen *Back-up gelukt* of *Back-up mislukt* (waarom het mislukte staat in de melding, en in de tekst die verschijnt als je de muis op het label houdt); bij het downloaden uit de lijst hoeveel er al binnen is. Bij herstellen zie je het uploaden (met megabytes), het controleren van het bestand
en daarna het herstellen zelf, met bij printbestanden *printbestand 4 van 10*. Na de controle vraagt de app om bevestiging; **daarna draait het herstel op de server als achtergrondtaak** (tabel `backup_jobs`, geen onderdeel van een back-up):
je kunt de pagina verlaten of de browser sluiten en het gaat door. Open *Instellingen → Beheer → Back-up* weer, dan zie je de stand of de uitkomst; is het klaar, dan laadt de app opnieuw met de teruggezette instellingen. Mislukt het, dan staat er waarom
en is er niets veranderd (het vervangen is één transactie). Er loopt hooguit één herstel tegelijk. Een herstel dat 15 minuten niet vooruitkwam (de server was herstart) wordt als onderbroken gemeld; ook dan is er niets veranderd.
Het geüploade bestand staat tot het herstel klaar is als `.restore-<token>` onder `DATA_PATH/uploads` en wordt daarna, of na een uur, verwijderd.

De grootte: een herstel mag tot 2 GB zijn, en elk model daarin hoogstens `MAX_UPLOAD_MB` (standaard 50 MB), net als een gewone upload. Een proxy of CDN vóór de app moet zo'n body doorlaten
(zie *Limieten buiten de repository*: Cloudflare Free stopt bij 100 MB, nginx staat standaard op 1 MB); past je back-up daar niet doorheen, gebruik dan de database-kopie en de uploads-map hierboven.
Een volledige kopie van de database (`backup_db.py`) en de map met uploads blijft de manier voor een back-up van de hele server, zie
*Back-up en herstel* (onder Beheer) hierboven.

### Automatische back-ups

**Standaard elke 12 uur maakt de server zelf een back-up**, dezelfde als *Maak back-up* met *Printbestanden (STL/3MF) meenemen*: een ZIP-bestand met
`backup.json` (alles hierboven, dus ook de bestellingen met hun factuurnummers, bewaarde factuur-PDF's en labels van de vervoerder, het factuursjabloon en het logo) en elk
STL/3MF-bestand los onder `files/`. Ook hier zitten er **geen** gebruikers, passkeys, wachtwoorden of andere inloggegevens in. De bestanden staan op de
server in `DATA_PATH/backups/auto` en heten `printpricing-auto-JJJJ-MM-DD-UUMMSSZ.zip` (de tijd in UTC). **Standaard blijven de nieuwste 14 bewaard**, een week:
is er een nieuwe helemaal geschreven, dan verdwijnt de oudste. Andere bestanden in die map raakt de app niet aan.

**Instellen** doet een beheerder bovenaan die kaart: een **schakelaar** (standaard aan; uit laat de bestaande back-ups staan en maakt er geen meer), **hoe vaak** (elke 0,5, 1, 2, 7 of 14 dagen; standaard 0,5, dus elke 12 uur) en het **aantal te bewaren back-ups** (0 tot en met 60; standaard 14). Een lager aantal ruimt de oudste meteen op. Bij **0** worden geen automatische back-ups bewaard: er worden er geen gemaakt en de bestaande worden verwijderd. De keuzes staan in de database (`app_state`); *Terug naar fabrieksinstellingen* zet de standaardwaarden terug, de back-ups zelf blijven staan.

Onder de instellingen staat wanneer de volgende komt.

Hoe het loopt:

- Elke webworker kijkt een minuut na de start en daarna elke 5 minuten of de nieuwste back-up zo oud is als de gekozen tijd (12 uur, standaard; of er nog geen is). Eén worker maakt hem
  (een slot in de tabel `app_state`); een worker die halverwege stopt, laat het slot na 2 uur los. Na een herstart of een update komt er dus binnen een paar
  minuten een nieuwe als de laatste ouder is dan de gekozen tijd.
- Het tijdstip van de laatste komt uit de bestandsnamen, niet uit de database: een herstel of *Terug naar fabrieksinstellingen* begint de klok niet opnieuw.
  Zolang de app niet is ingericht (nog geen eigenaar, ook direct na de fabrieksinstellingen) en terwijl een herstel loopt, wordt er geen gemaakt; zo duwt een
  lege database nooit een echte back-up weg.
- Een back-up wordt eerst onder een tijdelijke naam (`.tmp-…`) geschreven en pas als hij compleet op schijf staat hernoemd. Mislukt het (bijvoorbeeld een
  volle schijf), dan blijven de bestaande back-ups staan, staat de reden in rood op de kaart en probeert de app het na een uur opnieuw. Een tijdelijk bestand
  dat een crash achterliet, wordt later opgeruimd.
- *Terug naar fabrieksinstellingen* laat de back-ups op de server staan, automatisch en handmatig (ze staan buiten `DATA_PATH/uploads`): na de eerste start zet je er een terug.
- **Ruimte:** elke back-up bevat alle printbestanden, dus reken op ongeveer het aantal te bewaren back-ups (standaard 14) keer de map `uploads/` plus de database, plus de back-ups die je zelf maakt (die blijven staan tot je ze verwijdert). Ze staan op dezelfde schijf als de data
  die ze beschermen: kopieer er af en toe een van de server af (*Downloaden*, of de map `DATA_PATH/backups/auto`).
- In `.env` of `docker-compose.yml` is niets in te stellen: de keuzes hierboven staan in de app. De container maakt de map `DATA_PATH/backups/auto` bij het
  starten zelf aan en geeft hem aan de gebruiker `app`; de rest van `DATA_PATH/backups` blijft van `scripts/update.sh`.

### Back-ups op de server

*Instellingen → Beheer → Back-up → Back-ups op de server* toont **alle** back-ups in `DATA_PATH/backups/auto`, nieuwste eerst: de automatische (*Automatisch*)
en de back-ups die je met *Maak back-up* maakte (*Handmatig*, `printpricing-manual-JJJJ-MM-DD-UUMMSSZ.zip` of `.json`), met datum, tijd, grootte en, bij een
JSON-bestand, *zonder printbestanden*. Een handmatige back-up telt **niet** mee voor het aantal te bewaren automatische back-ups, schuift het schema niet op en wordt
nooit door de app opgeruimd, ook niet bij aantal 0; hij blijft staan tot je hem zelf verwijdert. Per back-up staan er drie knoppen:

- **Downloaden** (pijl omlaag) geeft het bestand zoals het op de server staat (met voortgang). Je kunt het later terugzetten met *Herstellen uit back-up…*,
  ook op een andere installatie.
- **Terugzetten** (pijl rond) werkt als *Herstellen uit back-up…*, zonder upload: de server kopieert de back-up naar de wachtrij (`.restore-<token>` onder
  `DATA_PATH/uploads`), controleert hem helemaal en laat zien wat er terugkomt; na jouw bevestiging vervangt hetzelfde achtergrondherstel alles in één keer.
  De back-up zelf blijft staan.
- **Verwijderen** (prullenbak) haalt de back-up van de server, automatisch of handmatig. Dat kan niet ongedaan worden gemaakt, dus de app vraagt eerst of jij
  het bent: met je **passkey**, of met je **wachtwoord** (plus een code uit de authenticator-app of een back-upcode als je tweestapsverificatie hebt). Die bevestiging
  geldt alleen voor die ene back-up en telt voor de blokkade net als inloggen. Andere bestanden in de map kan de app niet verwijderen.

**Verificatie mislukt bij een passkey?** De app zegt in de browser bewust alleen *Verificatie mislukt.*; de reden staat in het log van de container
(`docker compose logs app | grep "passkey"`, in Home Assistant het logboek van de app), bijvoorbeeld:

- *this passkey is not registered here*: je wachtwoordmanager bood een passkey aan die de app niet (meer) kent, bijvoorbeeld een van vóór
  *Terug naar fabrieksinstellingen* of van een ander account. Kies de passkey die bij dit account hoort, en ruim de oude op in je wachtwoordmanager.
- *sign count …*: de teller van de passkey liep niet op. Dat gebeurt als dezelfde passkey via de synchronisatie van je wachtwoordmanager op
  meerdere apparaten staat en elk apparaat zijn eigen teller bijhoudt. Bevestig dan met je wachtwoord en code, of gebruik de passkey van het apparaat waarmee je hem het laatst gebruikte.
- *no open challenge matches it*: de bevestiging duurde langer dan 5 minuten, of werd twee keer verstuurd. Probeer het opnieuw.

## Fabrieksinstellingen

*Instellingen → Systeem → Opruimen → Terug naar fabrieksinstellingen…* zet de app terug zoals direct na de installatie. Het verwijdert **alles**:
berekeningen, bestellingen met factuurnummers, klanten, printers, tarieven, rollen, de filamentbibliotheek, instellingen, het factuursjabloon
en logo, de geüploade bestanden, de OpenAI-sleutel, meldingsaanmeldingen en ook alle gebruikers en openstaande uitnodigingen, met hun passkeys, herstelcodes en wachtwoorden. Alleen de database zelf en
je `.env` blijven staan. Het kan niet ongedaan worden gemaakt: maak eerst een back-up (*Back-up en herstel*) en download hem als je iets wilt bewaren.

De knop opent **eerst de waarschuwing** (wat verdwijnt, ook je eigen passkeys, en wat blijft), dan het veld waarin je het woord **`RESET`** typt; zonder dat woord doet de server niets, ook niet met een geldige bevestiging. Wat **blijft**: je `.env` (met `SETUP_CODE`, `SESSION_SECRET`, de VAPID-sleutels), de image, `DATA_PATH/backups` (de dumps van `scripts/update.sh` en de automatische back-ups) en je accounts bij andere diensten (zoals OpenAI; alleen de sleutel in de app verdwijnt). Daarna volgt een laatste vraag (“alle gegevens worden nu definitief gewist”) en pas dan de bevestiging hieronder. Er is **geen herstart** nodig: alle toestand staat in de database en de uploadmap, en de server begint bij het volgende verzoek gewoon opnieuw met een lege database. De reset laat één regel achter in het logboek van de container (hoeveel tabellen zijn geleegd en hoeveel bestanden zijn verwijderd, met hun namen; nooit inhoud). Weet je het niet zeker: kopieer eerst de map `DATA_PATH` of maak een back-up; de reset biedt er zelf geen aan.

De app vraagt om bevestiging met de verificatiemethode die je gebruikt: een verse passkey-bevestiging, of, als wachtwoord-login aan staat en de passkey op dit
apparaat niet werkt, je wachtwoord plus een code (authenticator of back-upcode); dat telt voor de blokkade net als inloggen. Daarna sta je weer op het
welkomstscherm: je doorloopt de eerste start opnieuw, met de `SETUP_CODE` uit `.env`, en maakt een nieuwe passkey en nieuwe herstelcodes. Bestel-, factuur- en
berekeningsnummers beginnen weer bij 1; wil je ze behouden, herstel dan een back-up na de eerste start.
