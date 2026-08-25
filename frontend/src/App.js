import React, { useEffect, useState } from "react";

const API = {
  users: "/api/users",
  products: "/api/products",
  orders: "/api/orders",
  payments: "/api/payments"
};

function requestOptions(method = "GET", body = null, auth = false) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";

  if (auth) {
    const token = localStorage.getItem("access_token");
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }

  return {
    method,
    headers,
    ...(body ? { body: JSON.stringify(body) } : {})
  };
}

async function apiFetch(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(data.detail || "Request failed");
  }

  return data;
}

function LoginPage({ onLogin }) {
  const [mode, setMode] = useState("login");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [message, setMessage] = useState("");

  const submit = async (e) => {
    e.preventDefault();
    setMessage("");

    try {
      if (mode === "register") {
        await apiFetch(`${API.users}/auth/register`, requestOptions("POST", form));
        setMessage("Registration successful. Please login.");
        setMode("login");
        setForm({ name: "", email: form.email, password: "" });
      } else {
        const result = await apiFetch(
          `${API.users}/auth/login`,
          requestOptions("POST", {
            email: form.email,
            password: form.password
          })
        );

        localStorage.setItem("access_token", result.access_token);
        localStorage.setItem("logged_user", JSON.stringify(result.user));
        onLogin();
      }
    } catch (error) {
      setMessage(error.message);
    }
  };

  return (
    <div className="auth-page">
      <div className="auth-card">
        <h1>🛍️ MicroStore</h1>
        <p>{mode === "login" ? "Login to continue" : "Create your account"}</p>

        {message && <div className="message">{message}</div>}

        <form onSubmit={submit}>
          {mode === "register" && (
            <input
              placeholder="Name"
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          )}

          <input
            type="email"
            placeholder="Email"
            required
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />

          <input
            type="password"
            placeholder="Password (minimum 8 characters)"
            minLength={8}
            required
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />

          <button type="submit">
            {mode === "login" ? "Login" : "Create Account"}
          </button>
        </form>

        <button
          className="link-button"
          onClick={() => {
            setMode(mode === "login" ? "register" : "login");
            setMessage("");
          }}
        >
          {mode === "login"
            ? "New user? Create account"
            : "Already registered? Login"}
        </button>
      </div>
    </div>
  );
}

function App() {
  const [loggedIn, setLoggedIn] = useState(
    Boolean(localStorage.getItem("access_token"))
  );

  if (!loggedIn) {
    return <LoginPage onLogin={() => setLoggedIn(true)} />;
  }

  return <Dashboard onLogout={() => {
    localStorage.removeItem("access_token");
    localStorage.removeItem("logged_user");
    setLoggedIn(false);
  }} />;
}

function Dashboard({ onLogout }) {
  const [tab, setTab] = useState("products");
  const [products, setProducts] = useState([]);
  const [orders, setOrders] = useState([]);
  const [payments, setPayments] = useState([]);
  const [profile, setProfile] = useState(null);
  const [message, setMessage] = useState("");

  const loadProducts = async () => {
    try {
      setProducts(await apiFetch(`${API.products}/products`, requestOptions()));
    } catch (e) {
      setMessage(e.message);
    }
  };

  const loadOrders = async () => {
    try {
      setOrders(await apiFetch(`${API.orders}/orders`, requestOptions("GET", null, true)));
    } catch (e) {
      setMessage(e.message);
    }
  };

  const loadPayments = async () => {
    try {
      setPayments(await apiFetch(`${API.payments}/payments`, requestOptions("GET", null, true)));
    } catch (e) {
      setMessage(e.message);
    }
  };

  const loadProfile = async () => {
    try {
      setProfile(
        await apiFetch(
          `${API.users}/me`,
          requestOptions("GET", null, true)
        )
      );
    } catch (e) {
      setMessage(e.message);
    }
  };

  useEffect(() => {
    loadProducts();
    loadOrders();
    loadPayments();
    loadProfile();
  }, []);

  const createOrder = async (product) => {
    try {
      await apiFetch(
        `${API.orders}/orders`,
        requestOptions("POST", {
          product_id: product.id,
          quantity: 1
        }, true)
      );
      setMessage("Order created successfully.");
      loadOrders();
    } catch (e) {
      setMessage(e.message);
    }
  };

  const createPayment = async (order) => {
    try {
      await apiFetch(
        `${API.payments}/payments`,
        requestOptions("POST", {
          order_id: order.id,
          method: "CARD"
        }, true)
      );
      setMessage("Payment created successfully.");
      loadPayments();
    } catch (e) {
      setMessage(e.message);
    }
  };

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>MicroStore</h1>
          <span>
            Welcome {profile?.name || JSON.parse(localStorage.getItem("logged_user") || "{}").name || "User"}
          </span>
        </div>

        <button onClick={onLogout}>Logout</button>
      </header>

      <nav className="nav">
        <button className={tab === "products" ? "active" : ""} onClick={() => setTab("products")}>
          Products
        </button>
        <button className={tab === "profile" ? "active" : ""} onClick={() => setTab("profile")}>
          My Profile
        </button>
        <button className={tab === "orders" ? "active" : ""} onClick={() => setTab("orders")}>
          My Orders
        </button>
        <button className={tab === "payments" ? "active" : ""} onClick={() => setTab("payments")}>
          My Payments
        </button>
      </nav>

      <main>
        {message && <div className="message">{message}</div>}

        {tab === "products" && (
          <section className="card">
            <h2>Products</h2>
            <p>These products are public and visible to every user.</p>

            <div className="product-grid">
              {products.map((product) => (
                <div className="product-card" key={product.id}>
                  <div className="product-icon">📦</div>
                  <h3>{product.name}</h3>
                  <p>{product.description}</p>
                  <h3>₹{Number(product.price).toLocaleString()}</h3>
                  <p>Stock: {product.stock}</p>
                  <button onClick={() => createOrder(product)}>
                    Create Order
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}

        {tab === "profile" && (
          <section className="card">
            <h2>My Profile</h2>
            {profile ? (
              <>
                <p><strong>ID:</strong> {profile.id}</p>
                <p><strong>Name:</strong> {profile.name}</p>
                <p><strong>Email:</strong> {profile.email}</p>
              </>
            ) : (
              <p>Loading...</p>
            )}
          </section>
        )}

        {tab === "orders" && (
          <section className="card">
            <h2>My Orders</h2>
            {orders.length === 0 ? (
              <p>No orders for this user.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Product</th>
                    <th>Quantity</th>
                    <th>Total</th>
                    <th>Status</th>
                    <th>Payment</th>
                  </tr>
                </thead>
                <tbody>
                  {orders.map((order) => (
                    <tr key={order.id}>
                      <td>{order.id}</td>
                      <td>{order.product_id}</td>
                      <td>{order.quantity}</td>
                      <td>₹{order.total_amount}</td>
                      <td>{order.status}</td>
                      <td>
                        <button onClick={() => createPayment(order)}>
                          Pay
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}

        {tab === "payments" && (
          <section className="card">
            <h2>My Payments</h2>
            {payments.length === 0 ? (
              <p>No payments for this user.</p>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>ID</th>
                    <th>Order</th>
                    <th>Amount</th>
                    <th>Method</th>
                    <th>Status</th>
                    <th>Reference</th>
                  </tr>
                </thead>
                <tbody>
                  {payments.map((payment) => (
                    <tr key={payment.id}>
                      <td>{payment.id}</td>
                      <td>{payment.order_id}</td>
                      <td>₹{payment.amount}</td>
                      <td>{payment.method}</td>
                      <td>{payment.status}</td>
                      <td>{payment.transaction_reference}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        )}
      </main>
    </div>
  );
}

export default App;
