# Eos Autosave

Þjónninn afritar vistaðar skrár úr ShowArchive á einu eða fleiri ETC Eos ljósaborðum. Hann geymir eldri útgáfur og tekur við OSC-boðum frá Companion. Hann gefur borðinu enga vistunarskipun.

## Proxmox VE

Keyrðu í Shell á Proxmox-vélinni sem root. Skriftan stofnar nýjan óforréttinda Debian 13 LXC-gám á amd64 með næsta lausa númeri, 2 CPU, 1 GiB minni og 32 GiB diski. Hún notar DHCP á vmbr0, local fyrir sniðmát og local-lvm fyrir disk. Athugaðu geymslur með `pvesm status` og tryggðu netsamband við GitHub, Debian, PyPI og ljósaborðin. Þessi uppsetning hefur ekki verið prófuð á raunverulegum Proxmox-þjóni.

```bash
curl -fSL https://raw.githubusercontent.com/davidthr/eos-autosave/main/proxmox.sh -o eos-install.sh
less eos-install.sh
bash eos-install.sh
```

Skriftan spyr um CT-númer, nafn, geymslur, disk, örgjörva, minni, swap, sjálfræsingu, netbrú, VLAN, eldvegg, IPv4, gátt, DNS og tímabelti. Staðfestu með j og veldu root-lykilorð og sérstakt admin-lykilorð fyrir vefinn. Gámurinn er áfram óforréttinda Debian 13. Til að forvelja önnur gildi má skipta síðustu skipuninni út fyrir `CTID=215 STORAGE=local-zfs TEMPLATES=local BRIDGE=vmbr1 DISK_GB=64 bash eos-install.sh`. Ef uppsetning stöðvast eftir stofnun gáms er hann áfram til. Athugaðu `pct list` áður en þú reynir aftur.

Við nýja uppsetningu notarðu valið admin-lykilorð. Við viðgerð birtist sjálfvirkt lykilorð ef admin var óskráður. Opnaðu HTTPS-slóðina sem prentast út, berðu SHA-256 fingrafar sjálfundirritaða skilríkisins saman við úttakið og skráðu þig inn sem **admin**. Festu IP-tölu gámsins í DHCP. Leyfðu TCP 443 frá stjórnendum og UDP 8790 frá Companion. Ekki beina þessum portum út á internetið. Þjónninn þarf TCP 445 að borðunum. Veldu einkanet fyrir eth0.

### Ef uppsetning stöðvast áður en kóðinn er sóttur

Fyrir sérstakan Debian-gám þar sem /opt/eos-autosave og eos-server vantar má nota `bash eos-install.sh --repair 104` með nýjustu útgáfu af proxmox.sh í PVE Shell. Staðfestu rétt CT-númer með `pct list`. Þetta setur upp pakka og breytir nginx í þeim gámi. Enginn nýr gámur er stofnaður. Ef Git-eintakið er þegar til skaltu nota uppfærsluskriftuna í staðinn.

### Uppfærsla

Taktu öryggisafrit af gámnum fyrst. Keyrðu í Proxmox Shell þegar afritun er ekki í gangi. Skiptu 215 út fyrir númerið þitt.

```bash
pct exec 215 -- /usr/local/bin/eos-update
```

Ef gamla skipunin svarar ekki eða vantar skaltu keyra nýju uppfærsluskriftuna beint í PVE Shell. Hún notar núverandi gám og krefst þess að Git-eintakið sé í /opt/eos-autosave. Staðfestu númerið með `pct list`. Ekki keyra tvær uppfærslur samtímis.

```bash
curl -fSL https://raw.githubusercontent.com/davidthr/eos-autosave/main/deploy/update.sh -o eos-update.sh && bash eos-update.sh 215
```

Skipunin sækir main með git fetch og git merge --ff-only, setur upp háð, keyrir próf og endurræsir þjónusturnar. Kóði er í /opt/eos-autosave, gagnagrunnur í /data og skrár í /backups. Uppfærsla flytur engin gögn frá Mac. Stillingar og afrit eru utan Git. Uppfærslur eru handvirkar og keyra kóða úr repoinu sem root inni í gámnum. Skoðaðu breytingar fyrir uppfærslu.

- Annáll með `pct exec 215 -- journalctl -u eos-server -u eos-relay -n 60`
- Nýtt lykilorð með `pct exec 215 -- htpasswd -B /etc/nginx/eos.passwd admin`
- Endurnýjaðu sjálfundirritað skilríki fyrir lok gildistíma (365 dagar) eða settu upp eigið í /etc/nginx/eos.crt og /etc/nginx/eos.key og endurhladdu nginx.

## Docker á Mac

Keyrðu `docker compose up -d --build` úr verkefnismöppunni. Fyrir uppfærslu keyrirðu `git pull --ff-only` og svo sömu Docker-skipun. Opnaðu http://127.0.0.1:8787 og skráðu hvert borð með IPv4-fangi og SMB-aðgangi að ShowArchive (SMB 2/3, TCP 445). Veldu lesaðgang ef hægt er.

Veldu **Bæta við tíma** og merktu við vikudaga. Endurtaktu fyrir fleiri tíma. Allir tímar miðast við Ísland. Auð áætlun virkjar eingöngu OSC. Þjónninn þarf að vera í gangi á valinni mínútu. Tímum sem falla niður er sleppt. Viðmótið les stöðu úr staðbundnum gagnagrunni. Engar reglulegar stöðuathuganir fara á borðin.

## Companion

Á Mac með Colima tekur relay.py við UDP á en0 og localhost og sendir gild boð í gáminn á 127.0.0.1:8787. Eftir uppsetningu eða breytingu á relay.py skaltu keyra `python3 install-relay.py` einu sinni. Móttakarinn ræsist við innskráningu. Til að stöðva hann má nota `launchctl bootout gui/$(id -u)/is.eosautosave.relay`.

Opnaðu **OSC og Companion**. Veldu UDP-port (1024–65535, sjálfgefið 8790) og vistaðu. Bíddu eftir að virkt port breytist. Ef portið er upptekið heldur fyrra portið áfram að virka. Aðeins tæki á sama undirneti og þjónninn og staðbundnar sendingar eru leyfð. OSC hefur enga auðkenningu. Skráðu IP-fang Companion í viðmótinu til að takmarka utanaðkomandi boð við þá vél.

Veldu Generic OSC í Companion, sláðu inn vistfang þjónsins og virkt UDP-port úr viðmótinu. Sendu stök OSC-boð með slóð borðsins, t.d. /backup/1 og heiltölunni 1. 0 er hunsað. Slökkva má á OSC fyrir einstök borð eða velja eigið heiti. Boðum meðan afritun stendur yfir er sleppt. Eldveggur þjónsins þarf að leyfa móttökuna.

Skipunin sækir þegar vistaðar skrár. Til að vista virka sýningu fyrst má senda sér boð beint frá Companion á Eos með /eos/macro/NUMER/fire og 1.0 þar sem NUMER er númer fyrirfram prófaðs vistunarmakróss á borðinu. Bíddu þar til vistun lýkur áður en þú sendir afritunarboð.

## Geymsla

Docker-útgáfan á Mac er fyrir staðbundna notkun án innskráningar. Í Proxmox sér nginx um innskráningu. Gagnagrunnurinn data/boards.db geymir SMB-lykilorð ódulkóðuð. Verndaðu möppuna og diskinn. Afrit fara í backups eftir auðkenni borðs. Engin sjálfvirk eyðing er virk. Skrár með sömu stærð og sama breytingartíma teljast óbreyttar. Tómar skrár eru ekki afritaðar. Sæktu útgáfur undir Skrár og útgáfur og prófaðu endurheimt í Eos. Í útgáfumöppu má sannreyna skrá með `shasum -a 256 -c .sha256sum`.

Sjálfgefinn SMB-notandi er EOS. Lykilorð má vera autt. Við breytingar heldur auður reitur fyrra lykilorði nema merkt sé við „Fjarlægja vistað lykilorð“.

## Uppfærsla í vefviðmótinu

Efst sést útgáfunúmer og Git-auðkenni keyrandi kóða. Samanburður við main á GitHub fer fram við opnun og á 15 mínútna fresti meðan síðan er opin. „Leita að uppfærslu“ endurnýjar samanburðinn (15 sekúndna lágmarksbil). Smelltu á GitHub til að skoða breytinguna. Taktu öryggisafrit áður en þú staðfestir **Uppfæra**. Þjónninn bíður eftir yfirstandandi afritun, en áætluð boð og OSC geta fallið niður við uppfærslu. Uppfærslan krefst trausts á kóðanum á main. Hún keyrir með root-réttindum í LXC eða Docker-aðgangi notandans á Mac. Engin sjálfvirk bakfærsla.

- Nýir Proxmox-gámar fá þjónustuna sjálfkrafa. Fyrir eldri gáma keyrirðu einu sinni `pct exec 215 -- /usr/local/bin/eos-update` með réttu númeri. Annáll með `journalctl -u eos-updater` inni í gáminum.
- Á Mac með docker-compose og réttu Docker context keyrirðu `EOS_REVISION=$(git rev-parse HEAD) docker-compose up -d --build` úr hreinu Git-eintaki og síðan `python3 install-updater.py`. Uppfærsluþjónninn keyrir við innskráningu, byggir úr sérstöku Git-eintaki í ~/Library/Application Support/Eos Autosave/release og notar sömu gagnamöppur. Hann breytir hvorki vinnueintakinu né Mac-móttakaranum. Við breytingar á hjálparforritum skaltu sækja main og keyra viðeigandi uppsetningarskrift aftur. Annáll í ~/Library/Application Support/Eos Autosave/update.log.

## Tengja Instilling

Eos keyrir áfram sjálfstætt og bein innskráning með admin er áfram í boði. Eftir uppfærslu í 0.3.0 eða nýrra skaltu keyra í PVE Shell (skiptu 104 út fyrir rétt númer ef þarf).

```bash
pct exec 104 -- /usr/local/bin/eos-pair
```

Skipunin býr til nýjan tengilykil og ógildir eldri lykil. Sláðu IP-tölu, SHA-256 fingrafar án forskeytis og lykil inn í **Eos afrit → Tengja þjón** sem stjórnandi í Instilling yfir HTTPS. Ekki birta lykilinn í annálum eða á skjáskotum. Leyfðu Instilling að tengjast TCP 443 á Eos-gámnum. Notaðu fast IP-fang eða DHCP-festingu. Paraðu aftur eftir endurnýjun skilríkis. Lykillinn hefur stjórnunarréttindi að afritunarþjónustunni. Við afturköllun má keyra eos-pair og sleppa því að vista nýja lykilinn í Instilling.

## Niðurhal í Instilling

Frá Eos Autosave 0.4.0 styður /download/<id>?archive=all ZIP-streymi með öllum útgáfum eins borðs. Upprunaleg slóð er varðveitt undir möppu fyrir breytingartíma í nanósekúndum og stærð í bætum. ZIP krefst hvorki SMB-tengingar né tímabundins afrits á disknum.

Þegar /run/<id> er kallað fær biðlarinn auðkenni afritunar. /boards sýnir stöðu síðustu handvirku beiðni í job. Við fullan árangur vísar job.file í nýjustu sýningarskrána á borðinu við þessa yfirferð. Ófullgerð afritun, villa eða tómt borð skilar engri skrá. Við endurræsingu glatast biðstaðan en varðveitt afrit haldast.

## Eos-makró og afrit frá útgáfu 0.5.0

Virkjaðu OSC fyrir borðið. Stilltu OSC TX á Eos á IP-tölu afritunarþjónsins og UDP-port móttakarans (sjálfgefið 8790). Leyfðu umferð frá borðinu í eldvegg. Skiptu 1 út fyrir OSC-heiti borðsins ef það er skilgreint, annars númer þess.

* Til að ræsa afritun úr Eos skaltu nota `Send_String` með `/autosave/1=1` í makrói. Ef þú vilt vista breytingar á borðinu fyrst skaltu setja vistun og næga bið á undan boðinu. Þjónninn les eingöngu þegar vistaðar skrár. Boðið kallar ekki á annað makró.
* Valfrjáls vistun fyrir tímasett afrit þarf sérstakt makró sem vistar á borðinu, bíður eftir vistun og sendir `/saved/1=1`. Veldu númer þess og rétt OSC RX port borðsins í stillingum. Þjónninn sendir `/eos/macro/fire` með númerinu og hættir við afritun ef svar vantar eftir tilgreindan tíma (45 sekúndur sjálfgefið). Svar staðfestir aðeins að boð barst. Prófaðu vistun og endurheimt utan sýningartíma. Númer 0 slekkur á virkni.
* Aðeins skráð IP-tala borðsins má senda þessi tvö boð. Companion notar áfram `/backup/1`. Valkvætt svar á stillt IP og UDP-port Companion (9000 sjálfgefið) er `/autosave/status/1` með heiltölunni 0 í bið, 1 í vinnslu, 2 í lagi, 3 villa eða 4 viðvörun. Viðbótin `/last` gefur Unix-tíma síðustu heilu afritunar.

Sjá [dæmi ETC um Send_String](https://community.etcconnect.com/control_consoles/eos-family-consoles/f/eos-family-show-control-support-midi-smpte-osc-rtc-etc/61449/is-there-any-way-to-automise-a-button-triggering-a-command-in-a-magic-sheet-with-a-macro).

## Varðveisla og NAS

SHA-256 er sannreynt staðbundið eftir leit og daglega. Vöktun á mínútu fresti les stöðu þjónsins án þess að tengjast borðinu. Sjálfgefin viðvörun kemur við minna en 10% laust pláss eða 48 klst. án nýrrar útgáfu, jafnvel þótt leit hafi tekist. Veldu 0 klst. til að slökkva á aldursviðvörun.

Dagleg hreinsun er valfrjáls og eyðir staðbundnum skrám varanlega. Sjálfgefið eftir virkjun geymast allar útgáfur í 30 daga frá afritun og ein á hvern UTC-dag þar til þær verða 365 daga gamlar. Verndaðar útgáfur og síðasta afrit hverrar slóðar haldast. Merking ein og sér verndar ekki útgáfu.

Fyrir aukaafrit skaltu tengja skrifanlega NAS-möppu við /mirror inni í gáminum, setja tóma skrá .eos-mirror á NAS-diskinn sjálfan og endurræsa þjónustuna. Virkjaðu svo aukaafrit á hverju borði og keyrðu sannprófun. Hreinsun sleppir NAS og stöðvast við greinda villu í sannprófun eða afritun á NAS. Geymdu einnig sjálfstæð afrit af /data með stillingum, merkingum og lyklum.
