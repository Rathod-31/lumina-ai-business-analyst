import './styles.css'
export const metadata = {title:'Lumina · Sales workspace', description:'Explore sales by group and inspect every calculation.'}
export default function RootLayout({children}:{children:React.ReactNode}) {
  return <html lang="en"><body>{children}</body></html>
}
