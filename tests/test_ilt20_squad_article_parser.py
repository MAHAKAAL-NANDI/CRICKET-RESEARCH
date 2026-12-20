import unittest

from scripts.fetch_match_squads import _parse_ilt20_squad_article

class ILT20SeasonSquadArticleTests(unittest.TestCase):
    def test_extracts_exact_team_lists_from_official_season_article(self):
        article = """
        <html><body>
        <h4>DP World ILT20 Season 5 Full Squads</h4>
        <p>Abu Dhabi Knight Riders: Abdul Mannan Ali, Abdullah Tarakhail, Ajay Kumar,
        Alishan Sharafu, Amshi De Silva, Andre Fletcher, Andre Russell, Arab Gul,
        Colin Munro, Finn Allen, Gulbadin Naib, Ibrar Ahmad, Jakeem Pollard,
        Jason Holder (C), Khalil Gurbaz, Lorcan Tucker, Matthew Tromp, Michael Pepper,
        Moeen Ali, Muhammad Rohid, Qais Ahmad, Ravija Sandaruwan, Sunil Narine,
        Tahir Zaman, Usman Tariq</p>
        <p>Desert Vipers: Abdullah Ahmadzai, Andries Gous, Babar Azam, Bilal Tahir,
        David Payne, Fakhar Zaman, Harry Tector, Hassan Nawaz, Ishtiaq Ahmed, Joe Clarke,
        Khuzaima Bin Tanveer, Mujeeb Ur Rahman, Nangeyalia Kharote, Naseem Shah,
        Nilansh Keswani, Saleem Safi, Sanjay Pahal, Shadab Khan (C), Shimron Hetmyer,
        Tom Curran, Ummer Abbas, Vriitya Aravind, Wali Muhammad</p>
        <p>Dubai Capitals: Aayan Khan, Anudeep Chenthamara, Darwish Rasooli,
        Dushmantha Chameera, Faf du Plessis, Haider Ali, Hassan Khan, Karim Janat,
        Luke Wood, Marcus Stoinis, Mark Adair</p>
        <p>Gulf Giants: Akeal Hosein, Alick Athanaze, Alzarri Joseph, Awais Ahmed,
        Azmatullah Omarzai, Blessing Muzarabani, Curtis Campher, David Miller,
        David Wiese, Dhruv Parashar, Haider Razzaq, Heinrich Klaasen (C),
        Ibrahim Zadran, Imran Mir, Imtiaz Khan, Liam Livingstone, Matiullah Khan,
        Meet Bhavsar, Rahmanullah Gurbaz, Sagar Kalyan, Shamar Joseph,
        Shubham Ranjane, Tabraiz Shamsi, Wahidullah Zadran</p>
        <p>MI Emirates: A, B, C, D, E, F, G, H, I, J, K</p>
        <p>Sharjah Warriorz: A, B, C, D, E, F, G, H, I, J, K</p>
        </body></html>
        """
        adkr = _parse_ilt20_squad_article(article, "Abu Dhabi Knight Riders")
        giants = _parse_ilt20_squad_article(article, "Gulf Giants")
        self.assertEqual(len(adkr), 25)
        self.assertEqual(len(giants), 24)
        self.assertIn("Jason Holder", adkr)
        self.assertNotIn("Jason Holder (C)", adkr)
        self.assertIn("Heinrich Klaasen", giants)
        self.assertNotIn("Heinrich Klaasen (C)", giants)

    def test_rejects_wrong_team_and_short_roster(self):
        article = """
        <h4>DP World ILT20 Season 5 Full Squads</h4>
        <p>Abu Dhabi Knight Riders: A, B, C, D, E, F, G, H, I, J</p>
        <p>Gulf Giants: A, B, C, D, E, F, G, H, I, J</p>
        """
        self.assertEqual(_parse_ilt20_squad_article(article, "Abu Dhabi Knight Riders"), [])
        self.assertEqual(_parse_ilt20_squad_article(article, "Dubai Capitals"), [])

if __name__ == "__main__":
    unittest.main()
