import json

with open("restaurants.json", encoding="utf-8") as f:
    restaurants = json.load(f)
with open("dishes.json", encoding="utf-8") as f:
    dishes = json.load(f)

print("=== TWIGGY - Food Delivery ===")
print("Namaste Pragna 🙏")

while True:
    print("\n1. Restaurants chudali")
    print("2. Dishes chudali")
    print("3. Exit")
    choice = input("Neeku edi kavali? 1 / 2 / 3 : ")

    if choice == "1":
        city = input("Ee city? : ")
        for r in restaurants:
            if r["city"].lower() == city.lower():
                print("-", r["name"], "|", r["cuisine"], "|", r["rating"])
                break
        else:
            print("Dorakaledhu")

    elif choice == "2":
        food = input("Em dish kavali? : ")
        count = 0
        for d in dishes:
            if food.lower() in d["name"].lower():
                print("-", d["name"], "| Rs.", d["price"])
                count = count + 1
                if count == 5:
                    break
        if count == 0:
            print("Dorakaledhu")

    elif choice == "3":
        print("Bye Pragna! Thanks for using Twiggy ❤️")
        break
