import Link from "next/link";

export default function Home() {
  return (
    <main className="page-center">
      <h1>Twiggy</h1>
      <p>Order food with Genie. Account types: Customer, Restaurant, Delivery Partner. Authentication is planned; this is the RBAC scaffolding phase.</p>
      <ul>
        <li><Link href="/login">Login</Link></li>
        <li><Link href="/register">Register</Link></li>
        <li><Link href="/genie">Customer workspace</Link></li>
        <li><Link href="/restaurant/dashboard">Restaurant workspace</Link></li>
        <li><Link href="/delivery/dashboard">Delivery workspace</Link></li>
      </ul>
    </main>
  );
}
