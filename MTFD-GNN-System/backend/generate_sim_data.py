"""
生成模拟评论CSV文件（500条）
运行：conda activate mtfd_web && cd backend && python generate_sim_data.py
需要在 import_data.py 之后运行，因为需要从数据库读取已有的用户和商品ID
"""
import csv
import random
from datetime import datetime, timedelta
from app import create_app, db
from app.models import Reviewer, Product

POSITIVE = [
    "Great product, highly recommend!", "Excellent quality, very satisfied.",
    "Amazing deal, works perfectly.", "Love it! Fast shipping.",
    "Best purchase this year!", "Wonderful, exceeded expectations.",
    "Very happy, would buy again.", "Perfect gift idea!",
    "Outstanding quality for price.", "Fantastic, no complaints!",
    "Exactly what I needed.", "Super fast delivery, great product.",
    "Top notch quality.", "Really good, works as advertised.",
    "Couldn't be happier!", "Solid product, well made.",
    "Impressive quality, great value.", "Five stars, absolutely love it.",
    "Very well made, looks premium.", "Great customer experience overall.",
]

NEGATIVE = [
    "Terrible quality, broke immediately.", "Waste of money, do not buy.",
    "Very disappointed, not as described.", "Awful product, returning it.",
    "Worst purchase ever.", "Poor quality, feels cheap.",
    "Does not work at all.", "Misleading description.",
    "Arrived damaged.", "Save your money, it's garbage.",
    "Completely useless product.", "Fell apart after first use.",
    "Nothing like the pictures.", "Very poor craftsmanship.",
    "Would give zero stars if possible.",
]

NEUTRAL = [
    "It's okay, nothing special.", "Average, you get what you pay for.",
    "Decent quality.", "Not bad, not great.", "Works as expected.",
    "Meets basic needs.", "Acceptable for the price.", "So-so product.",
]


def main():
    app = create_app()
    with app.app_context():
        reviewers = db.session.query(Reviewer.id, Reviewer.fraud_ratio).all()
        products = db.session.query(Product.id).all()

        if not reviewers or not products:
            print('数据库中没有数据，请先运行 import_data.py')
            return

        reviewer_list = [(r.id, r.fraud_ratio) for r in reviewers]
        product_ids = [p.id for p in products]

        # 分出高风险和低风险用户
        high_risk = [r for r in reviewer_list if r[1] > 0.3]
        low_risk = [r for r in reviewer_list if r[1] <= 0.3]

        output_path = 'data/sim_reviews.csv'
        import os
        os.makedirs('data', exist_ok=True)

        base_date = datetime(2025, 6, 1)

        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow(['reviewer_id', 'product_id', 'rating', 'review_text', 'review_date'])

            for i in range(500):
                # 40%概率选高风险用户
                if random.random() < 0.4 and high_risk:
                    rid, frat = random.choice(high_risk)
                else:
                    rid, frat = random.choice(low_risk) if low_risk else random.choice(reviewer_list)

                pid = random.choice(product_ids)
                date = base_date + timedelta(days=random.randint(0, 120), hours=random.randint(0, 23))

                # 高风险用户倾向给极端评分
                if frat > 0.5 and random.random() < 0.6:
                    rating = random.choice([5.0, 5.0, 5.0, 1.0])
                else:
                    rating = random.choice([1.0, 2.0, 3.0, 3.0, 4.0, 4.0, 5.0])

                if rating >= 4:
                    text = random.choice(POSITIVE)
                elif rating <= 2:
                    text = random.choice(NEGATIVE)
                else:
                    text = random.choice(NEUTRAL)

                writer.writerow([rid, pid, rating, text, date.strftime('%Y-%m-%d')])

        print(f'已生成 500 条模拟评论 → {output_path}')
        print('CSV格式: reviewer_id,product_id,rating,review_text,review_date')


if __name__ == '__main__':
    main()
