# Cold Read

Penulis tahu apa yang adegan itu *maksudkan*. Pembaca baru tidak. Cold read memberi satu bab kepada pembaca yang tidak tahu outline, bible, atau rencana apa pun, lalu menanyakan apa yang benar-benar sampai.

Konsep ini diadaptasi dari `book-writer-skill` (MIT).

## Perintah

```bash
novel cold-read 13
```

Menghasilkan `output/cold-reads/bab-13.md` berisi teks bab dan delapan pertanyaan. Berikan berkas itu kepada agent baru atau pembaca manusia.

## Aturan

- Jangan beri outline, timeline, bible, atau opini penulis.
- Untuk bab lanjutan, boleh tambahkan ringkasan singkat tanpa spoiler di atas teks.
- Pembaca hanya membaca sekali, berurutan.
- Jangan minta pembaca menulis ulang atau memperbaiki. Minta reaksi, bukan solusi.
- Simpan hasilnya di `output/cold-reads/bab-13-hasil.md` atau dokumen terpisah.

## Pertanyaan

1. **Hook.** Di mana kamu mulai tertarik? Kutip barisnya.
2. **Bosan.** Di mana perhatianmu pergi? Kutip barisnya.
3. **Bingung.** Di mana kamu tidak yakin siapa, di mana, kapan, atau kenapa?
4. **Rasa.** Apa yang kamu rasakan, dan di mana? Mana yang terasa diceritakan, bukan dialami?
5. **Percaya.** Di mana tokoh atau peristiwa berhenti terasa nyata?
6. **Suara.** Kalau nama dan tag dialog dihapus, bisakah kamu membedakan siapa bicara?
7. **Kenal.** Baris mana yang terasa sudah sering dibaca?
8. **Lanjut.** Apakah kamu mau membaca bab berikutnya? Pertanyaan apa yang menarikmu?

## Membaca hasil

- Catatan yang muncul dari dua pembaca, atau yang cocok dengan temuan `check`, patuhi lebih dulu.
- Reaksi pembaca adalah bukti, bukan perintah. Niat penulis tetap penentu.
- `check` yang bersih bukan berarti babnya bekerja. Cold read menguji hal yang tidak bisa dihitung skrip.

## Batas

Ini bukan pengganti pembaca beta manusia. Agent baru tetap membawa bias model. Gunakan sebagai sinyal tambahan, bukan putusan.
