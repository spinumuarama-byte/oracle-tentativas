"""Tenta criar a máquina grátis (Ampere A1) na Oracle, em São Paulo.
Idempotente: se a rede ou a máquina já existem, só confere. Lê a configuração
do segredo OCI_PACOTE (base64 de um JSON com config, key e ssh) — nada sensível fica no código.
Uso: python criar_servidor.py [ocpus]   (2 => 2 OCPU/12 GB, 1 => 1 OCPU/6 GB)
Saída: grava resultado.txt com PRONTA <ip> ou SEM_CAPACIDADE."""
import base64, json, os, sys, tempfile, oci

OCPU = int(sys.argv[1]) if len(sys.argv) > 1 else 2
pac = json.loads(base64.b64decode(os.environ["OCI_PACOTE"]))
tmp = tempfile.mkdtemp()
key_path = os.path.join(tmp, "k.pem")
with open(key_path, "w") as f: f.write(pac["key"])
CFG = {k: pac["config"][k] for k in ("user", "fingerprint", "tenancy", "region")}
CFG["key_file"] = key_path
oci.config.validate_config(CFG)
COMP, SSH_PUB = CFG["tenancy"], pac["ssh"].strip()
NAME, SHAPE = "spin-servidor", "VM.Standard.A1.Flex"
idn, net, cmp = oci.identity.IdentityClient(CFG), oci.core.VirtualNetworkClient(CFG), oci.core.ComputeClient(CFG)
M = oci.core.models

def fim(txt):
    open("resultado.txt", "w").write(txt); print(txt); sys.exit(0)

ativas = [i for i in cmp.list_instances(COMP).data if i.display_name == NAME and i.lifecycle_state not in ("TERMINATED", "TERMINATING")]
if not ativas:
    vcn = [v for v in net.list_vcns(COMP).data if v.display_name == "spin-vcn" and v.lifecycle_state == "AVAILABLE"][0]
    sub = [s for s in net.list_subnets(COMP, vcn_id=vcn.id).data if s.lifecycle_state == "AVAILABLE"][0]
    imgs = cmp.list_images(COMP, operating_system="Canonical Ubuntu", operating_system_version="24.04", shape=SHAPE,
                           sort_by="TIMECREATED", sort_order="DESC").data
    img = [i for i in imgs if "Minimal" not in i.display_name][0]
    inst = None
    for ad in [a.name for a in idn.list_availability_domains(COMP).data]:
        try:
            inst = cmp.launch_instance(M.LaunchInstanceDetails(
                compartment_id=COMP, availability_domain=ad, display_name=NAME, shape=SHAPE,
                shape_config=M.LaunchInstanceShapeConfigDetails(ocpus=OCPU, memory_in_gbs=OCPU * 6),
                source_details=M.InstanceSourceViaImageDetails(image_id=img.id, boot_volume_size_in_gbs=100),
                create_vnic_details=M.CreateVnicDetails(subnet_id=sub.id, assign_public_ip=True, hostname_label="spin"),
                metadata={"ssh_authorized_keys": SSH_PUB})).data
            print(f"Criando máquina ({OCPU} OCPU)"); break
        except oci.exceptions.ServiceError as e:
            print(f"Sem vaga ({OCPU} OCPU): {e.status} {e.message}")
    if not inst:
        fim("SEM_CAPACIDADE")
else:
    inst = ativas[0]; print("Máquina já existe:", inst.lifecycle_state)

inst = oci.wait_until(cmp, cmp.get_instance(inst.id), "lifecycle_state", "RUNNING", max_wait_seconds=900).data
vnic = net.get_vnic(cmp.list_vnic_attachments(COMP, instance_id=inst.id).data[0].vnic_id).data
fim(f"PRONTA {vnic.public_ip}")
