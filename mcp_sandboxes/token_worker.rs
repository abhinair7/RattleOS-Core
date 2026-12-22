//! Trusted one-shot PKCS#11 bridge. Supervisor-only pipes; never expose as an MCP tool.
use cryptoki::{
    context::{CInitializeArgs, Pkcs11},
    mechanism::{
        Mechanism, MechanismType,
        aead::GcmParams,
        rsa::{PkcsMgfType, PkcsPssParams},
    },
    object::{Attribute, KeyType, ObjectClass},
    session::UserType,
    types::AuthPin,
};
use std::{
    error::Error,
    io::{self, Read, Write},
};
fn bytes(input: &mut impl Read, max: usize) -> Result<Vec<u8>, Box<dyn Error>> {
    let mut n = [0; 4];
    input.read_exact(&mut n)?;
    let len = u32::from_le_bytes(n) as usize;
    if len > max {
        return Err("size".into());
    }
    let mut v = vec![0; len];
    input.read_exact(&mut v)?;
    Ok(v)
}
fn run() -> Result<(), Box<dyn Error>> {
    let mut input = io::stdin().lock();
    let args: Vec<String> = std::env::args().collect();
    if args.len() != 6 {
        return Err("arguments".into());
    }
    let pin = AuthPin::new(String::from_utf8(bytes(&mut input, 256)?)?);
    let iv = bytes(&mut input, 12)?;
    let aad = bytes(&mut input, 16384)?;
    let value = bytes(&mut input, 67108880)?;
    let module = Pkcs11::new(&args[1])?;
    module.initialize(CInitializeArgs::OsThreads)?;
    let mut slots = Vec::new();
    for slot in module.get_slots_with_token()? {
        if module.get_token_info(slot)?.serial_number().trim() == args[2] {
            slots.push(slot);
        }
    }
    if slots.len() != 1 {
        return Err("token".into());
    }
    let session = module.open_ro_session(slots[0])?;
    session.login(UserType::User, Some(&pin))?;
    let mut filter = vec![
        Attribute::Label(args[3].as_bytes().to_vec()),
        Attribute::Token(true),
        Attribute::Sensitive(true),
        Attribute::Extractable(false),
        Attribute::AlwaysSensitive(true),
        Attribute::NeverExtractable(true),
    ];
    let action = args[4].as_str();
    let mut nonce = iv.clone();
    let mech = match (action, args[5].as_str()) {
        ("seal" | "open", "aes256") => {
            if nonce.len() != 12 || aad.is_empty() {
                return Err("profile".into());
            }
            filter.extend([
                Attribute::Class(ObjectClass::SECRET_KEY),
                Attribute::KeyType(KeyType::AES),
                Attribute::ValueLen(32u64.into()),
                Attribute::Encrypt(true),
                Attribute::Decrypt(true),
            ]);
            Mechanism::AesGcm(GcmParams::new(&mut nonce, &aad, 128u64.into())?)
        }
        ("sign", "pss") => {
            filter.extend([
                Attribute::Class(ObjectClass::PRIVATE_KEY),
                Attribute::KeyType(KeyType::RSA),
                Attribute::Sign(true),
            ]);
            Mechanism::RsaPkcsPss(PkcsPssParams {
                hash_alg: MechanismType::SHA256,
                mgf: PkcsMgfType::MGF1_SHA256,
                s_len: 32u64.into(),
            })
        }
        ("sign", "p256") => {
            filter.extend([
                Attribute::Class(ObjectClass::PRIVATE_KEY),
                Attribute::KeyType(KeyType::EC),
                Attribute::Sign(true),
                Attribute::EcParams(vec![6, 8, 42, 134, 72, 206, 61, 3, 1, 7]),
            ]);
            Mechanism::Ecdsa
        }
        _ => return Err("profile".into()),
    };
    let keys = session.find_objects(&filter)?;
    if keys.len() != 1 {
        return Err("key".into());
    }
    let result = match action {
        "seal" => session.encrypt(&mech, keys[0], &value)?,
        "open" => session.decrypt(&mech, keys[0], &value)?,
        "sign" if value.len() == 32 && iv.is_empty() && aad.is_empty() => {
            session.sign(&mech, keys[0], &value)?
        }
        _ => return Err("action".into()),
    };
    if iv != nonce {
        return Err("nonce".into());
    }
    io::stdout().write_all(&result)?;
    Ok(())
}
fn main() {
    if run().is_err() {
        std::process::exit(1)
    }
}
