def test_index_returns_coming_soon_page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"10-min Delivery" in response.data
    assert b"Coming Soon" in response.data
    assert b"WhatsApp" in response.data
