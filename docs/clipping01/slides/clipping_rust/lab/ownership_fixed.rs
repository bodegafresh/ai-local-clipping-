fn main() {
    let title = String::from("clip");
    let borrowed = &title;
    println!("{title} {borrowed}");
}
