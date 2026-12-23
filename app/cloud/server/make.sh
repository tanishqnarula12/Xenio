# XENIO Cloud: makes one small server in your Azure account, with sizes that Azure gives free for 750 hours a month.
# Paste all of it in Azure Cloud Shell (Bash). It prints one line at the end: copy that line back into XENIO.
# If the line to Azure drops on the way, connect again and paste it again: it finds what is there and goes on from it.
# Everything is in one resource group, "xenio-cloud": delete that group and all of it is gone.
bash <<'XENIO'
KEY='@KEY@'
G=xenio-cloud
trap '' HUP  # the browser may lose its line to Azure: the work goes on without it
az() { command az "$@" --only-show-errors </dev/null 9>&-; }
say() { printf '\n%s\n' "$*"; }
state() { az vm show -g $G -n xenio --query provisioningState -o tsv 2>/dev/null; }
clear_away() { az group delete -n $G --yes -o none 2>/dev/null; }

if command -v flock >/dev/null; then  # pasted a second time while the first one is still at it
  exec 9>"$HOME/.$G.lock"
  flock -n 9 || { say "It is still running from before. Waiting for it (up to five minutes)..."; flock -w 900 9; }
fi

if [ "$(az group show -n $G --query properties.provisioningState -o tsv 2>/dev/null)" = Deleting ]; then
  say "Azure is still clearing away the last try. Waiting for it..."
  az group wait -n $G --deleted --timeout 900 -o none 2>/dev/null
fi
going=$(az deployment group list -g $G --query "[?properties.provisioningState=='Running'].name | [0]" -o tsv 2>/dev/null)
if [ -n "$going" ]; then
  say "Azure is still making the server from before. Waiting for it (two or three minutes)..."
  az deployment group wait -g $G -n "$going" --created --timeout 900 -o none 2>/dev/null
fi
case "$(state)" in
  Succeeded|Updating|"") ;;
  Failed|Deleting) say "The last try did not work out. Clearing it away..."; clear_away ;;
  *) az vm wait -g $G -n xenio --created --timeout 600 -o none 2>/dev/null ;;
esac

if [ -z "$(state)" ]; then
  say "Getting your account ready (about a minute)..."
  for p in Compute Network Storage; do az provider register -n Microsoft.$p --wait -o none; done
  places=$(az policy assignment list --query "[].parameters.listOfAllowedLocations.value[]" -o tsv 2>/dev/null | sort -u)
  near="centralindia southindia southeastasia eastasia uaenorth westeurope northeurope swedencentral eastus westus2"
  if [ -n "$places" ]; then  # a student account may use only a few regions: the nearest first, then its others
    near="$(for n in $near; do echo "$places" | grep -x "$n"; done) $(for p in $places; do case " $near " in (*" $p "*) ;; (*) echo "$p" ;; esac; done)"
  fi
  made=
  for place in $near; do
    az group show -n $G -o none 2>/dev/null || az group create -n $G -l "$place" -o none 2>/dev/null || continue
    for size in Standard_B2ats_v2 Standard_B1s Standard_B2pts_v2; do
      image=Canonical:ubuntu-24_04-lts:server:latest
      [ $size = Standard_B2pts_v2 ] && image=Canonical:ubuntu-24_04-lts:server-arm64:latest
      server=(-g $G -n xenio -l "$place" --size $size --image $image --admin-username xenio --ssh-key-values "$KEY"
              --storage-sku Premium_LRS --os-disk-size-gb 64 --public-ip-sku Standard --nsg-rule SSH -o none)
      echo "Trying $size in $place"
      az vm create "${server[@]}" --validate 2>/dev/null || continue
      say "Making the server: $size in $place (two or three minutes)..."
      if az vm create "${server[@]}"; then made=1; break 2; fi
      say "Azure did not have it after all. Cleaning up and trying the next..."
      clear_away
      az group create -n $G -l "$place" -o none
    done
  done
  if [ -z "$made" ]; then
    say "Azure offered none of its free sizes in the regions your account may use. Nothing was made."
    az group delete -n $G --yes --no-wait -o none 2>/dev/null
    exit
  fi
fi

say "Asking the server for its own key, so that XENIO knows it talks to the right one..."
for try in 1 2 3 4 5 6; do
  ip=$(az vm show -d -g $G -n xenio --query publicIps -o tsv 2>/dev/null)
  host=$(az vm run-command invoke -g $G -n xenio --command-id RunShellScript --scripts "cat /etc/ssh/ssh_host_ed25519_key.pub" --query "value[0].message" -o tsv 2>/dev/null | grep -o 'ssh-ed25519 [A-Za-z0-9+/=]*')
  [ -n "$ip" ] && [ -n "$host" ] && break
  [ "$try" = 6 ] || sleep "${PAUSE:-15}"
done
if [ -z "$ip" ] || [ -z "$host" ]; then
  say "Your server is there, but it does not answer yet. Wait two minutes and paste the same command again."
  exit
fi
say "Done. Copy this whole line into XENIO:"
printf '\nXENIO %s %s\n\n' "$ip" "$host"
XENIO
