from locust import HttpUser, task, between
import random
import string

def random_url():
    chars = string.ascii_lowercase
    return "https://jwtsecrets.com/" + ''.join(random.choices(chars, k=5))

class URLShortenerUser(HttpUser):
    wait_time = between(1, 3)  

    @task(2) 
    def redirect_short_url(self):
        code = "4bfY1q"
        self.client.get(f"/r/{code}")

    @task(1)
    def create_short_url(self):
        self.client.post(
            "/shorten",
            json={"target": random_url()}
        )

    @task(1)
    def view_analytics(self):
        code = "4bfY1q"
        self.client.get(f"/analytics/{code}")